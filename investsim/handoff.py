"""File handoff for a player run by a chatbot (an LLM such as Claude).

Each chatbot player gets a folder, ``handoff/<name>/``. Give the chatbot access
to that folder only, never to the save file. The folder holds:

  README.md     how to play and how to write orders (written once per game)
  turn.md       this week's briefing: your account, news, market, economy, rivals
  companies.md  research on every company
  orders.txt    written BY THE CHATBOT: its moves for this week
  results.md    written by the game: what happened to the last orders
  memo.md       the chatbot's own notes, replaced by its `memo` order lines

Everything is built from PublicView and the player's own account (what a human
sees on screen), so nothing hidden leaks out. Files are replaced, never
appended to, and news is shown once, so a long game costs a steady, small
number of tokens per week.
"""
import io
import os
import re
from contextlib import redirect_stdout
from typing import List, Optional, Tuple

from . import accounts, data, findings, news, quantum
from .models import Account, GameState
from .ui import HELP, money, parse_number

ROOT = "handoff"


def folder(name: str, root: str = ROOT) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "player"
    return os.path.join(root, safe)


def _write(path: str, text: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def capture(fn, *args, **kwargs) -> str:
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn(*args, **kwargs)
    return buf.getvalue().strip("\n")


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------
class Order:
    def __init__(self, line_no: int, text: str, action: str, ticker: str = "", amount: str = "", side: str = ""):
        self.line_no, self.text, self.action = line_no, text, action
        self.ticker, self.amount, self.side = ticker, amount, side


def _amount_ok(amount: str) -> bool:
    a = amount.lower()
    if a in ("all", "max"):
        return True
    if a.endswith("%"):
        v = parse_number(a[:-1])
        return v is not None and 0 < v <= 100
    v = parse_number(a)
    return v is not None and v > 0


def parse_orders(text: str, week: int, tickers: List[str]) -> Tuple[List[Order], List[str], List[str], Optional[int], bool]:
    """Returns (orders, notes, errors, week_in_file, has_end)."""
    orders, notes, errors = [], [], []
    file_week, has_end = None, False
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if has_end:
            errors.append("line %d: text after END: %r" % (i, raw.strip()))
            continue
        parts = line.split()
        word = parts[0].lower().rstrip(":")
        if word == "week":
            if len(parts) != 2 or not parts[1].isdigit():
                errors.append("line %d: write the week as 'WEEK %d'" % (i, week))
            else:
                file_week = int(parts[1])
            continue
        if word in ("end", "done"):
            has_end = True
            continue
        if word in ("pass", "hold"):
            continue
        if word == "memo":
            continue
        if word == "note":
            notes.append(line.split(None, 1)[1] if len(parts) > 1 else "")
            continue
        if word in ("buy", "sell", "short", "cover"):
            if len(parts) != 3:
                errors.append("line %d: expected '%s TICKER AMOUNT', got %r" % (i, word, raw.strip()))
                continue
            t = parts[1].upper()
            if t not in tickers:
                errors.append("line %d: unknown ticker %r (tickers: %s)" % (i, parts[1], ", ".join(tickers)))
                continue
            amt = parts[2]
            if word in ("buy", "short") and amt.endswith("%") or word in ("sell", "cover") and amt.lower() == "max":
                errors.append("line %d: %s takes a dollar amount%s" % (
                    i, word, " or 'max'" if word in ("buy", "short") else ", 'all' or a percent like 50%"))
                continue
            if not _amount_ok(amt):
                errors.append("line %d: bad amount %r" % (i, amt))
                continue
            orders.append(Order(i, line, word, t, amt))
            continue
        if word in ("index", "tbills", "t-bills"):
            if len(parts) != 3 or parts[1].lower() not in ("buy", "sell"):
                errors.append("line %d: expected '%s buy AMOUNT' or '%s sell AMOUNT'" % (i, word, word))
                continue
            amt = parts[2]
            if amt.endswith("%") or amt.lower() == "max" or not _amount_ok(amt):
                errors.append("line %d: amount must be dollars or 'all', got %r" % (i, amt))
                continue
            orders.append(Order(i, line, "tbills" if word != "index" else "index", amount=amt, side=parts[1].lower()))
            continue
        if word == "quantum":
            n = parse_number(parts[2]) if len(parts) == 3 else None
            if len(parts) != 3 or parts[1].lower() != "buy" or n is None or n < 1 or n != int(n):
                errors.append("line %d: expected 'quantum buy UNITS' (a whole number), got %r" % (i, raw.strip()))
                continue
            orders.append(Order(i, line, "quantum", amount=parts[2], side="buy"))
            continue
        errors.append("line %d: unknown order %r" % (i, raw.strip()))
    if file_week is None:
        errors.append("missing the 'WEEK %d' line at the top" % week)
    return orders, notes, errors, file_week, has_end


def execute(st: GameState, a: Account, orders: List[Order]) -> List[str]:
    out = []
    for o in orders:
        if o.action in ("buy", "short"):
            dollars = accounts.buying_power(st, a) if o.amount.lower() in ("max", "all") else parse_number(o.amount)
            ok, msg = (accounts.buy if o.action == "buy" else accounts.short)(st, a, o.ticker, dollars)
        elif o.action in ("sell", "cover"):
            book = a.longs if o.action == "sell" else a.shorts
            held = book.get(o.ticker, 0.0)
            if held <= 0:
                ok, msg = False, "You have no %s position in %s." % ("long" if o.action == "sell" else "short", o.ticker)
            else:
                amt = o.amount.lower()
                if amt == "all":
                    shares = held
                elif amt.endswith("%"):
                    shares = held * parse_number(amt[:-1]) / 100
                else:
                    shares = parse_number(amt) / st.companies[o.ticker].price
                ok, msg = (accounts.sell if o.action == "sell" else accounts.cover)(st, a, o.ticker, min(shares, held))
        elif o.action == "index":
            if o.side == "buy":
                dollars = accounts.buying_power(st, a) if o.amount.lower() == "all" else parse_number(o.amount)
                ok, msg = accounts.buy_index(st, a, dollars)
            else:
                dollars = accounts.index_value(st, a) if o.amount.lower() == "all" else parse_number(o.amount)
                ok, msg = accounts.sell_index(st, a, dollars)
        elif o.action == "quantum":
            ok, msg = quantum.buy(st, a, parse_number(o.amount))
        else:
            if o.side == "buy":
                dollars = max(0.0, a.cash) if o.amount.lower() == "all" else parse_number(o.amount)
                ok, msg = accounts.buy_tbills(st, a, dollars)
            else:
                dollars = a.tbills if o.amount.lower() == "all" else parse_number(o.amount)
                ok, msg = accounts.sell_tbills(st, a, dollars)
        out.append("%s `%s` -> %s" % ("DONE  " if ok else "FAILED", o.text, msg))
    return out


# ---------------------------------------------------------------------------
# Files
#
# Token budget matters: a chatbot reads these every week for a whole game. So
# README.md holds everything that never changes (read once), turn.md holds the
# current state plus only what is NEW since the chatbot's last turn, and
# companies.md is a compact snapshot to consult only when needed. Every file is
# replaced, never appended to.
# ---------------------------------------------------------------------------
README = """# Investment Simulator - chatbot player handbook

You are **{name}**, a player in a turn-based stock market game. Everyone
started with $100,000; each turn is one week. Goal: the highest net worth at the
end (week {end}), and beat the Market Index. Rivals: other humans and 4 AI funds.

Read this file once. Each week read only `turn.md`: it has your account, the
market, and everything that happened since your last turn (news is never
repeated, so keep your own notes - see `memo` below).
`companies.md` is a full snapshot of every company (finances, CEO, last 4
results, analyst ratings, ongoing stories, insider filings, open rumors); open
it at the start or when you need detail, it is not required every week.
New conversation mid-game? Read README.md, memo.md, companies.md, turn.md.
Only read files in this folder; never look for the game's save file (it holds
hidden information - reading it is cheating).

## Turn
Write `orders.txt`. The game picks it up by itself, trades, deletes it, and
writes `results.md` (its contents also appear at the top of next week's
turn.md). If any line is wrong NOTHING is traded: results.md lists the errors,
the file becomes `orders.rejected.txt`, write it again.

```
WEEK 12
memo BANK long: thesis rate cuts; exit if PMI < 48. AUTO short till recall resolves.
note Rates look set to fall; adding to banks.
buy BANK 15000
sell TECH all
sell SHOP 50%
sell ENRG 4000
short AUTO 5000
cover PHRM all
index buy 10000
tbills sell all
END
```
- First line `WEEK n` (the week in turn.md), last line `END`. Lines run top to bottom.
- buy/short TICKER dollars|max (5000, 5k, 1.2m). sell/cover TICKER dollars|all|50%.
- index buy|sell dollars|all. tbills buy|sell dollars|all. `pass` = no trades.
- quantum buy UNITS (whole number): buys Quantum Singularity units, see below.
- `memo ...` lines REPLACE memo.md (your notes to yourself across weeks; keep it short).
  No memo lines = memo.md unchanged.
- `note ...` lines are shown to the other players (Table talk in their turn.md). The
  Catalyst Event Fund reads them too: talk a ticker up or down and it may follow for a
  few weeks, more readily if you are beating the index. `#` starts a comment.

## Rules
- Timing: orders fill right away, one line at a time, at current prices (the prices
  in turn.md). Then the AI funds trade, then the week's news, earnings and price moves
  happen, then interest, fees and dividends are booked, the Quantum Singularity
  coin is flipped (if you hold any), and margin is checked.
- If a line fails when it is carried out (e.g. not enough buying power, nothing to
  sell), only that line fails; the other lines still go through (see results.md).
- Exposure = longs + shorts + index fund. Cash and T-bills are not exposure.
  Quantum Singularity units are neither exposure nor net worth, and are never
  sold in a margin call or bankruptcy (they keep flipping only while you are solvent).
  Exposure max 2x net worth; buying power = 2x net worth - exposure (`max` uses it).
- Buying stocks or the index beyond your cash borrows on margin (cash goes negative)
  at policy rate + 2.5% a year, charged weekly. `index buy all` uses ALL buying
  power, so it borrows; buy a dollar amount to stay unlevered.
- T-bills must be paid in full with cash you have: no margin, no leverage.
  `tbills buy all` buys with all positive cash. They pay the policy rate, added
  weekly; cash pays 0. Sell them any time at face value, no cost.
- Shorting adds the sale proceeds to your cash. Shorts pay the company's dividends
  and a borrow fee (borrow% column in turn.md, a year, charged weekly). The fee
  follows short interest (companies.md): it rises when a stock has been falling, is
  under a short-seller attack, or is being shorted by players and funds in this game,
  and falls back as that fades. A crowded short gets expensive.
- Margin call: if equity falls under 25% of exposure at week end, every position is
  cut by the same fraction until equity is 35% of exposure, and T-bills are sold to
  repay the margin loan. Equity at zero or below: everything is closed, you are
  bankrupt and sit out the rest of the game.
- Trades pay bid/ask spread + price impact rising with size (worse in Low liquidity),
  and your trade nudges the price (the nudge fades over the following weeks).
  `sell`/`cover` with a dollar amount means that many dollars of shares at the
  current price; costs come out of it.
- Index fund holds every company by size, 0.05% fee to buy and to sell. No ticker,
  no shorting.

{help}

## Companies (static profile; sector cyclicality 1 = defensive .. 5 = very cyclical)
{companies}

## OOTW - Out of This World Enterprises: the lottery ticker (read this)
- The most volatile stock in the game by far: about 80% a year (every other stock
  is 20-32%). A normal week moves it 5-15%; a legendary week can add 30-90%.
- Its only news is its weekly findings bulletin: every week, by company policy, it
  announces its 3 greatest findings, good or bad (one line in turn.md, the impact of
  each find in brackets). The stock reprices AT ONCE, in the same step: you can never
  trade on a bulletin before the price has moved. Past bulletins do not predict the
  next one; there is no momentum and no mean reversion to exploit.
- Nothing about it is hidden: no rumors worth reading (any rumor about it is made up),
  insiders know nothing extra, analysts have no edge, earnings just add up the weeks.
- Shape of the return: fair on average (about 10% a year), but skewed. Most weeks are
  small losses (costs, duds); rare legendary weeks pay for them. Over a 2-year game it
  ends below its $500 start about 2 games in 3 (typical end ~$300); about 1 game in 5
  it loses 75%+, about 1 game in 6 it more than doubles. Treat it as a lottery ticket,
  not an investment you can analyse.
- Worst possible week: -33%, only when an expedition finds something catastrophic
  (illegal, cursed or dangerous to have found at all). Several bad weeks can still
  stack, so on margin it can wipe you out quickly.
- Very low liquidity: wide spread (about 0.6% each way plus impact), so trading it
  in and out every week is a slow bleed.
- Mildly counter-cyclical and barely follows the market, so a SMALL position can
  diversify. The AI funds cap it at a few percent of their money.

## Quantum Singularity: a permanent coin flip (read this before buying)
- $1,000 a unit, paid with cash you have (no margin). It can NEVER be sold and is
  NOT counted in net worth: buying a unit lowers your net worth by $1,000 for good.
- Every week, after interest and before the margin check, a coin is flipped for you.
  Heads it GIVES cash, tails it EATS cash: the current rate x $1,000 x your units.
- Both rates start at 2%. Each time a side fires, that side's rate rises by a random
  0.2-0.5%, up to 10%. The rates are yours, not per unit: new units use them as they are.
- No edge: 50/50 every week, and past flips say nothing about the next. On average
  the gives and eats roughly cancel, so the $1,000 a unit is mostly a cost. What it
  does is swing your cash: a give can rescue you from a margin call, an eat can
  push your cash negative (a margin loan), trigger a margin call, or bankrupt you.
- turn.md shows your units, rates and last flip. The AI funds never buy it.

## BLUE - Blue Energy Industries: the split company (read this)
- Two businesses in one stock. Bulk mana (sold to guilds, cities and the Council)
  behaves like an energy company: follows the economy and oil. Household mana (sold
  straight to homes) is defensive: households keep buying in a recession.
- At the start household is 40% of profit and bulk 60%. The split moves with the
  news and is shown at every set of results (companies.md). If household demand
  keeps winning, household can become the bigger half (in maybe 1 game in 6); then
  the stock swings less, shrugs off recessions and is valued more like a defensive.
- So the same news moves it differently over time: read which half a headline hits.
  Guilds, cities, rifts, contracts, strikes and permits = bulk. Households, homes,
  shoppers, families and its home products = household. Some news hits both (a
  containment breach: repair bill and lost bulk output, plus scared households).
- Household news comes in two kinds. Crazes and scares (a celebrity fad, pets
  turning blue) are big but mostly temporary, and the market tends to get carried
  away. Lasting shifts ("for good", "permanent": new rules, a rival leaving, a
  price cap) are smaller and stick, and the market tends to be slow to price them.
  Tendencies, not rules: some crazes stick.
- Household Mana Sales come out every 4 weeks (calendar): household sales vs a year
  ago. Like the business survey, they show the household side before results do;
  rumors can leak them and insiders know them.
- Its scandals are mostly embarrassing rather than serious: small fines and bills.
- A bit more volatile than ENRG (about 26% a year vs 24%). Analysts cover it,
  medium liquidity, dividend about 2.5%.

## Management styles (public reputations)
{styles}

## News outlets (rumor sources; their public track records are in turn.md)
{outlets}
A rumor about a dated event (results, a trial readout, a verdict) is judged on that
date. Any other rumor that has not come true within 20 weeks counts as wrong. Each
rumor shows the week it will be judged by.

## Analyst firms (graded: Buy right if stock beats market over 13 weeks, Sell if lags, Hold if within 5%)
{firms}
Ratings follow each firm's target: Buy = target over 5% above the price, Sell = over 5%
below, Hold = in between. Firms revisit a rating soon after the price moves through it.

Insider filings: pre-planned sales are routine; discretionary trades by executives can be telling.
"""

KIND_ORDER = ["macro", "earnings", "event", "corporate", "findings", "analyst", "insider", "rumor", "market"]


def _p(x: Optional[float], d: int = 0) -> str:
    """Compact signed percent: +3, -12.5."""
    if x is None:
        return "-"
    return ("%+." + str(d) + "f") % (x * 100)


def _m(x: float) -> str:
    """Compact money: $12.3k, $1.2M, $3.4B."""
    s = "-" if x < 0 else ""
    x = abs(x)
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "k")):
        if x >= div:
            return "%s$%.1f%s" % (s, x / div, suf)
    return "%s$%.0f" % (s, x)


def write_readme(ui, a: Account, root: str = ROOT) -> None:
    v = ui.view
    d = folder(a.name, root)
    os.makedirs(d, exist_ok=True)
    comps = []
    for t in v.tickers:
        i = v.company(t)
        comps.append("- %s %s | %s, cyclicality %d | liquidity %s | %s" % (
            t, i["name"], i["sector"], i["cycle_score"], i["liquidity"], i["description"]))
    sectors = sorted({v.company(t)["sector"] for t in v.tickers})
    comps.append("Sector notes: " + " ".join("%s: %s" % (s, data.SECTORS[s]["blurb"]) for s in sectors))
    styles = "\n".join("- %s: %s" % (k, txt.split(": ", 1)[-1]) for k, txt in data.MANAGEMENT_STYLES.items())
    outlets = "\n".join("- %s: %s" % (k, cfg["description"]) for k, cfg in data.OUTLETS.items())
    firms = "\n".join("- %s: %s" % (k, cfg["description"]) for k, cfg in data.ANALYST_FIRMS.items())
    end = ui.st.end_week or "never (endless game)"
    _write(os.path.join(d, "README.md"), README.format(
        name=a.name, end=end, help=HELP.strip(), companies="\n".join(comps), styles=styles,
        outlets=outlets, firms=firms))


def _news_lines(v, since: int) -> List[str]:
    st_week = v.week
    items = [n for n in v.news(st_week - since) if n.week > since]
    items.sort(key=lambda n: (n.week, KIND_ORDER.index(n.kind) if n.kind in KIND_ORDER else 99))
    multi = len({n.week for n in items}) > 1
    out = []
    for i, n in enumerate(items):
        when = "w%d " % n.week if multi else ""
        if n.kind == "findings":
            if n.ref == 0:      # one line per weekly bulletin: verdict | #1 | #2 | #3
                bulletin = findings.bulletin_lines(items[i:i + 4])[0]
                out.append("- %s%s | %s" % (when, bulletin[0], " | ".join(bulletin[1])))
            continue
        if n.kind == "rumor":
            c, tot, _ = v.outlet_record(n.source)
            r = v.rumor(n.ref)
            by = " [judged by w%d]" % r["deadline"] if r and not r["resolved"] else ""
            out.append("- %sRUMOR %s (%d/%d right): %s%s" % (when, n.source, c, tot, n.headline, by))
        else:
            out.append("- %s%s" % (when, n.headline))
    return out or ["- (no news)"]


def write_turn(ui, a: Account, root: str = ROOT) -> None:
    st, v = ui.st, ui.view
    d = folder(a.name, root)
    os.makedirs(d, exist_ok=True)
    if not os.path.exists(os.path.join(d, "README.md")):
        write_readme(ui, a, root)
    # News since the last briefing. Re-briefing the same week (e.g. after loading
    # a save) reuses the same starting point instead of re-sending a month.
    if a.memory.get("briefed_week") == st.week:
        since = a.memory.get("briefed_since", st.week - 1)
    elif a.memory.get("briefed_week") is not None:
        since = a.memory["briefed_week"]
    else:
        since = st.week - 4          # first briefing: a month of background
    left = ui.game.weeks_left()
    m = v.macro()
    eq = accounts.equity(st, a)
    hist = a.net_worth_history
    wk = hist[-1] / hist[-2] - 1 if len(hist) >= 2 and hist[-2] > 0 else 0.0
    out = ["# %s week %d%s. Orders: WEEK %d ... END in orders.txt" % (
        a.name, st.week, "" if left is None else " of %d (%d left after this)" % (st.end_week, left - 1), st.week)]

    res = os.path.join(d, "results.md")
    if os.path.exists(res):
        with open(res, encoding="utf-8") as f:
            body = [ln for ln in f.read().splitlines() if ln.strip() and not ln.startswith("#")]
        out.append("\n## Last orders\n" + "\n".join(body))

    out.append("\n## Account")
    out.append("Net worth %s (%s%% total, %s%% last wk) | cash %s | T-bills %s | index fund %s | "
               "buying power %s | exposure %.2fx (max 2x) | equity/exposure %s" % (
                   _m(eq), _p(eq / a.starting_cash - 1, 1), _p(wk, 1), _m(a.cash), _m(a.tbills),
                   _m(accounts.index_value(st, a)), _m(accounts.buying_power(st, a)),
                   accounts.gross_exposure(st, a) / max(eq, 1), "n/a" if not (a.longs or a.shorts or a.index_units)
                   else "%.0f%%" % (min(accounts.margin_ratio(st, a), 9.99) * 100)))
    pos = []
    for t, sh in sorted(a.longs.items()):
        p, b = v.price(t), a.cost_basis.get(t, v.price(t))
        pos.append("%s long %.1fsh cost %.2f val %s P/L %s%%" % (t, sh, b, _m(sh * p), _p(p / b - 1, 1)))
    for t, sh in sorted(a.shorts.items()):
        p, b = v.price(t), a.short_basis.get(t, v.price(t))
        pos.append("%s SHORT %.1fsh at %.2f val %s P/L %s%%" % (t, sh, b, _m(sh * p), _p(1 - p / b, 1)))
    out.append("Positions: " + ("; ".join(pos) if pos else "none"))
    if a.qs_units:
        out.append("Quantum Singularity (not in net worth): %s. Last flip: %s" % (
            quantum.status(a), ("gave " if a.qs_last > 0 else "ate ") + _m(abs(a.qs_last)) if a.qs_last else "none yet"))
    if (a.longs or a.shorts) and accounts.margin_ratio(st, a) < 0.3:
        out.append("!! MARGIN WARNING: below %.0f%% equity/exposure you are force-sold at week end."
                   % (accounts.MAINTENANCE_MARGIN * 100))
    forced = [x for x in a.log if _log_week(x) > since] if a.memory.get("briefed_week") is not None else []
    if forced:
        out.append("Forced by the game since your last turn: " + "; ".join(forced))

    out.append("\n## Market (returns in %; tgt = analyst consensus target vs price; rpt = next results week)")
    out.append("Index %.1f 1w %s since start %s | policy rate %.2f%% | oil $%.0f | PMI %.1f" % (
        v.index_level(), _p(v.index_ret(1), 1), _p(st.index_level / st.start_index - 1, 1),
        m["policy_rate"], m["oil"], m["pmi"]))
    out.append("tick price 1w 4w 13w 52w 52wLow-High P/E yield% epsYoY lastSurprise B/H/S tgt rpt borrow% mcap")
    for t in v.tickers:
        i = v.company(t)
        pe = v.pe(t)
        sur, _ = v.last_surprise(t)
        tgt, cnt = v.consensus(t)
        h = v.history(t, 52)
        out.append("%s %.2f %s %s %s %s %.0f-%.0f %s %.1f %s %s %d/%d/%d %s w%d %.1f %s" % (
            t, v.price(t), _p(v.ret(t, 1), 1), _p(v.ret(t, 4)), _p(v.ret(t, 13)), _p(v.ret(t, 52)), min(h), max(h),
            "%.1f" % pe if pe else "-", v.dividend_yield(t) * 100, _p(v.eps_growth(t)), _p(sur, 1),
            cnt["Buy"], cnt["Hold"], cnt["Sell"], _p(tgt / v.price(t) - 1), i["next_earnings"],
            i["borrow_fee"] * 100, _m(i["market_cap"])))

    out.append("\n## New since your last turn (%s)" % (
        "week %d" % st.week if since + 1 >= st.week else "weeks %d to %d" % (since + 1, st.week)))
    out.extend(_news_lines(v, since))

    # Notes since the last briefing; tracked by id because players take turns
    # within a week, so a note can arrive after this player's briefing that week.
    if a.memory.get("briefed_week") == st.week:
        seen = a.memory.get("chatter_seen_before", 0)
    else:
        seen = a.memory.get("chatter_seen", 0)
    new_talk = v.chatter(-10 ** 6, seen)
    talk = ["%s%s: \"%s\"" % ("w%d " % w if w != st.week else "", who, text)
            for w, who, text, _ in new_talk if who != a.name]
    a.memory["chatter_seen_before"] = seen
    a.memory["chatter_seen"] = max([seen] + [i for *_, i in new_talk])
    if talk:
        out.append("\n## Table talk (other players' notes)\n" + "\n".join("- " + x for x in talk))

    cal = ["w%d %s%s" % (w, t + " " if t else "", what) for w, t, what in v.calendar(8) if w >= st.week]
    out.append("\n## Calendar (next 8 weeks; other events can happen anytime)\n" + " | ".join(cal))

    def series(key, scale=100.0, fmt="%.1f"):
        return " ".join(fmt % (x * scale) for _, x in m[key][-4:])
    oil = m["oil_history"]
    out.append("\n## Economy (last 4 readings, oldest first)")
    out.append("Rate %.2f%%, next decision w%d (expected %.2f%%); history %s | GDP%% %s (next w%d) | "
               "inflation%% %s | PMI %s (next w%d; >50 = expansion, leads GDP) | oil 52w range $%.0f-%.0f" % (
                   m["policy_rate"], m["next_cb_week"], m["cb_expectation"], series("rate_history", 1, "%.2f"),
                   series("gdp_history"), m["next_data_week"], series("inflation_history"),
                   series("pmi_history", 1), m["next_pmi_week"], min(oil + [m["oil"]]), max(oil + [m["oil"]])))

    recs = []
    for outlet in data.OUTLETS:
        c, n, _ = v.outlet_record(outlet)
        recs.append("%s %d/%d" % (outlet, c, n))
    for firm in data.ANALYST_FIRMS:
        c, n, _ = v.analyst_record(firm)
        recs.append("%s %d/%d" % (firm, c, n))
    out.append("\n## Track records (right/graded)\n" + " | ".join(recs))

    out.append("\n## Standings (vs index %s%%)" % _p(st.index_level / st.start_index - 1, 1))
    rows = sorted(st.accounts, key=lambda x: -accounts.equity(st, x))
    for r in rows:
        req = max(1.0, accounts.equity(st, r))
        line = "%s%s %s%%" % (r.name, " (AI)" if r.is_ai else "", _p(req / r.starting_cash - 1, 1))
        if r.is_ai and not r.bankrupt:          # the same rival detail the Rivals screen shows
            hold = sorted(((sh * v.price(t), t) for t, sh in r.longs.items()), reverse=True)[:4]
            parts = ["%s %.0f%%" % (t, val / req * 100) for val, t in hold]
            parts += ["short %s %.0f%%" % (t, sh * v.price(t) / req * 100) for t, sh in r.shorts.items()]
            if r.index_units:
                parts.append("index %.0f%%" % (accounts.index_value(st, r) / req * 100))
            line += ": " + (", ".join(parts) or "cash")
            week_notes = r.memory.get("last_notes")
            if week_notes and week_notes[0] >= since:     # funds trade after the humans each week
                line += ". New moves: " + "; ".join(n.split(" ", len(r.name.split()))[-1] for n in week_notes[1])
        out.append("- " + line + (" BANKRUPT" if r.bankrupt else ""))

    _write(os.path.join(d, "turn.md"), "\n".join(out) + "\n")
    write_companies(ui, a, root)
    a.memory["briefed_since"] = since
    a.memory["briefed_week"] = st.week


def _log_week(entry: str) -> int:
    m = re.match(r"W(-?\d+) ", entry)
    return int(m.group(1)) if m else -10 ** 6


def write_companies(ui, a: Account, root: str = ROOT) -> None:
    st, v = ui.st, ui.view
    out = ["# Company snapshot, week %d (prices and returns are in turn.md)" % st.week]
    for t in v.tickers:
        i = v.company(t)
        out.append("\n## %s %s" % (t, i["name"]))
        out.append("CEO %s (since w%d, %s) | cash %s debt %s | dividend $%.2f/q | short interest %.1f%%" % (
            i["ceo"], i["ceo_since"], i["style"], _m(i["cash"]), _m(i["debt"]), i["dividend_q"],
            i["short_interest"] * 100))
        if i["household_share"] is not None:
            sales = v.mana_sales(t)[-6:]
            out.append("Split: household %.0f%% / bulk %.0f%% of profit at last results | Household Mana Sales "
                       "y/y: %s" % (i["household_share"] * 100, (1 - i["household_share"]) * 100,
                                    " ".join("w%d %s%%" % (w, _p(x, 1)) for w, x in sales) or "-"))
        es = v.earnings(t)[-4:]
        if es:
            out.append("Results: " + "; ".join("w%d EPS %.2f vs %.2f (%s%%) %s" % (
                e.week, e.eps, e.consensus, _p(e.surprise, 1), e.guidance_text) for e in es))
        rat = v.ratings(t)
        if rat:
            out.append("Analysts: " + "; ".join("%s %s $%.0f (w%d)" % (f, r, tg, w) for f, (r, tg, w) in rat.items()))
        stories = v.storylines(t)
        if stories:
            out.append("Ongoing: " + "; ".join(s["label"] for s in stories))
        ins = v.insider_trades(t, 26)
        if ins:
            out.append("Insiders 26w: " + "; ".join("w%d %s %s %s%s" % (
                x.week, x.who, "bought" if x.action == "buy" else "sold", _m(x.value),
                " (planned)" if x.planned else "") for x in ins[-5:]))
        rum = v.rumors(t)
        if rum:
            out.append("Open rumors: " + "; ".join("w%d %s: %s [judged by w%d]" % (
                r["week"], r["outlet"], r["headline"], r["deadline"]) for r in rum[-4:]))
    _write(os.path.join(folder(a.name, root), "companies.md"), "\n".join(out) + "\n")


def write_game_over(ui, a: Account, root: str = ROOT) -> None:
    d = folder(a.name, root)
    os.makedirs(d, exist_ok=True)
    _write(os.path.join(d, "turn.md"), "# GAME OVER - no more orders needed\n\n```\n%s\n```\n" % (
        capture(ui.leaderboard, True)))


def try_orders(st: GameState, a: Account, root: str = ROOT) -> Tuple[str, List[str], List[str]]:
    """Look for orders.txt. Returns (status, result_lines, notes) where status is
    'none' (no complete file yet), 'stale', 'rejected' or 'done'."""
    d = folder(a.name, root)
    path = os.path.join(d, "orders.txt")
    if not os.path.exists(path):
        return "none", [], []
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return "none", [], []
    orders, notes, errors, file_week, has_end = parse_orders(text, st.week, list(st.companies))
    if not has_end:
        return "none", [], []          # not finished (or still being written)
    if file_week is not None and file_week != st.week:
        errors = ["orders are for week %d but it is week %d" % (file_week, st.week)]
    if errors:
        report = "# Orders REJECTED (week %d)\n\nNothing was carried out. Fix these and write orders.txt again:\n\n%s\n" % (
            st.week, "\n".join("- " + e for e in errors))
        _write(os.path.join(d, "results.md"), report)
        os.replace(path, os.path.join(d, "orders.rejected.txt"))
        return "rejected", errors, notes
    lines = execute(st, a, orders) if orders else ["No trades (pass)."]
    eq = accounts.equity(st, a)
    summary = "Net worth after trading: %s. Cash %s. Buying power %s." % (
        money(eq), money(a.cash), money(accounts.buying_power(st, a)))
    body = "\n".join("- " + x for x in lines)
    report = "# Results of your week %d orders\n%s\n%s\n" % (st.week, body, summary)
    _write(os.path.join(d, "results.md"), report)
    for note in notes:
        news.add_chatter(st, a.name, note)
    memo = [ln.strip()[5:].strip() for ln in text.splitlines() if ln.strip().lower().startswith("memo ")]
    if memo:
        _write(os.path.join(d, "memo.md"), "\n".join(memo) + "\n")
    os.remove(path)
    rejected = os.path.join(d, "orders.rejected.txt")
    if os.path.exists(rejected):
        os.remove(rejected)
    return "done", lines, notes


def note_skipped(st: GameState, a: Account, root: str = ROOT) -> None:
    d = folder(a.name, root)
    os.makedirs(d, exist_ok=True)
    _write(os.path.join(d, "results.md"), "# Week %d\n\nYour turn was skipped by the host; no orders were carried out.\n" % st.week)
    path = os.path.join(d, "orders.txt")
    if os.path.exists(path):
        os.replace(path, os.path.join(d, "orders.stale.txt"))


def clear_stale(st: GameState, a: Account, root: str = ROOT) -> None:
    """Move aside an orders.txt left over from an earlier week."""
    d = folder(a.name, root)
    path = os.path.join(d, "orders.txt")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        m = re.search(r"^\s*week\s+(\d+)", f.read(), re.I | re.M)
    if m and int(m.group(1)) != st.week:
        os.replace(path, os.path.join(d, "orders.stale.txt"))
