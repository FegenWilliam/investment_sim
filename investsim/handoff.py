"""File handoff for a player run by a chatbot (an LLM such as Claude).

Each chatbot player gets a folder, ``handoff/<name>/``. Give the chatbot access
to that folder only, never to the save file. The folder holds:

  README.md     how to play and how to write orders (written once per game)
  turn.md       this week's briefing: your account, news, market, economy, rivals
  companies.md  research on every company
  orders.txt    written BY THE CHATBOT: its moves for this week
  results.md    written by the game: what happened to the last orders
  log.md        every past week's orders and results

Everything in these files comes from what a human player can see on screen
(the same UI screens, captured to text), so nothing hidden leaks out.
"""
import io
import os
import re
from contextlib import redirect_stdout
from typing import List, Optional, Tuple

from . import accounts
from .models import Account, GameState
from .ui import HELP, money, parse_number

ROOT = "handoff"
ORDER_WORDS = ("buy", "sell", "short", "cover", "index", "tbills", "note")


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
# ---------------------------------------------------------------------------
README = """# Investment Simulator - chatbot player handbook

You are **{name}**, a player in a turn-based stock market game. Everyone
started with $100,000. Each turn is one week. The goal is the highest net worth
at the end (week {end}), and to beat the Market Index.

## Each turn

1. Read `turn.md` (your account, this week's news, the market, the economy,
   rivals, and what happened to your last orders). `companies.md` has research
   on every company. `log.md` has your past orders and results.
2. Write your moves to `orders.txt` in this folder, in the format below.
3. The game picks the file up by itself, carries out the orders, deletes
   `orders.txt`, writes what happened to `results.md` and moves the game on.
   If the file has mistakes, nothing is carried out: `results.md` lists the
   errors, the file is renamed `orders.rejected.txt`, and you write it again.

Only read the files in this folder. Do not look for or open the game's save
file: it contains hidden information and reading it would be cheating.

## orders.txt format

```
WEEK 12
note Rates look set to fall; adding to banks.
buy BANK 15000
sell TECH all
sell RETL 50%
sell OILX 4000
short AUTO 5000
cover PHRM all
index buy 10000
index sell all
tbills buy 20000
tbills sell all
END
```

- The first line must be `WEEK n` with the week shown at the top of `turn.md`.
- The last line must be `END` (this tells the game the file is complete).
- One order per line, carried out from top to bottom.
- `buy` / `short` TICKER then dollars (`5000`, `5k`, `1.2m`) or `max` (all your
  buying power).
- `sell` / `cover` TICKER then dollars, `all`, or a percent of the position
  (`50%`).
- `index buy|sell` and `tbills buy|sell` take dollars or `all`.
- `note ...` lines are shown to the other players: use them to explain your
  thinking (optional). Anything after `#` is a comment.
- To do nothing this week, write just `WEEK n`, `pass` and `END`.

## Rules worth knowing

- Buying more than your cash borrows on margin (interest = policy rate + 2.5%).
  Total exposure is capped at 2x net worth. Below 25% equity you are force-sold
  at the end of the week; at zero you are bankrupt.
- Every trade pays a bid/ask spread plus price impact that grows with size;
  small, illiquid companies cost more to trade.
- Shorts pay the dividends and a yearly borrowing fee.
- T-bills pay the policy rate. Idle cash earns nothing.

{help}
"""


def write_readme(ui, a: Account, root: str = ROOT) -> None:
    d = folder(a.name, root)
    os.makedirs(d, exist_ok=True)
    end = ui.st.end_week or "never (endless game)"
    _write(os.path.join(d, "README.md"), README.format(name=a.name, end=end, help=HELP.strip()))


def write_turn(ui, a: Account, last_week: str = "", root: str = ROOT) -> None:
    """Briefing files for the coming turn, built from the same screens a human sees."""
    st = ui.st
    d = folder(a.name, root)
    os.makedirs(d, exist_ok=True)
    if not os.path.exists(os.path.join(d, "README.md")):
        write_readme(ui, a, root)
    left = ui.game.weeks_left()
    sections = [
        "# %s - %s" % (a.name, ui.week_text()),
        "Write your orders to `orders.txt` starting with `WEEK %d` and ending with `END`. "
        "See README.md for the format.%s" % (st.week, "" if left is None else " Weeks left after this one: %d." % (left - 1)),
    ]
    results_path = os.path.join(d, "results.md")
    if os.path.exists(results_path):
        with open(results_path, encoding="utf-8") as f:
            sections.append("## Your last orders\n\n" + f.read().strip())
    if last_week:
        sections.append("## What happened last week\n\n```\n%s\n```" % last_week)
    blocks = [
        ("Your portfolio", ui.portfolio, (a,)),
        ("News this week", ui.news_screen, (1,)),
        ("Market", ui.market_overview, ()),
        ("Calendar", ui.calendar_screen, ()),
        ("Economy", ui.economy_screen, ()),
        ("Rivals", ui.rivals_screen, ()),
        ("Sources and track records", ui.sources_screen, ()),
        ("News archive (8 weeks)", ui.news_screen, (8,)),
    ]
    for title, fn, args in blocks:
        sections.append("## %s\n\n```\n%s\n```" % (title, capture(fn, *args)))
    _write(os.path.join(d, "turn.md"), "\n\n".join(sections) + "\n")

    research = ["# Company research - %s" % ui.week_text()]
    for t in ui.view.tickers:
        research.append("## %s\n\n```\n%s\n```" % (t, capture(ui.company_screen, t, a)))
    _write(os.path.join(d, "companies.md"), "\n\n".join(research) + "\n")


def write_game_over(ui, a: Account, root: str = ROOT) -> None:
    d = folder(a.name, root)
    os.makedirs(d, exist_ok=True)
    _write(os.path.join(d, "turn.md"), "# GAME OVER\n\nNo more orders are needed.\n\n```\n%s\n\n%s\n```\n" % (
        capture(ui.leaderboard, True), capture(ui.portfolio, a)))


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
    report = "# Results of your week %d orders\n\n%s\n\n%s\n" % (st.week, body, summary)
    _write(os.path.join(d, "results.md"), report)
    with open(os.path.join(d, "log.md"), "a", encoding="utf-8") as f:
        f.write("## Week %d\n\nOrders:\n\n```\n%s\n```\n\n%s\n%s\n\n" % (st.week, text.strip(), body, summary))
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
