"""Terminal interface."""
import math
import os
import time
from typing import Dict, List, Optional

from . import accounts, ai, data, engine, findings, news, quantum
from .models import Account
from .public import PublicView
from .save import OldSaveError, load_game, save_game

SPARK = "▁▂▃▄▅▆▇█"
LINE = "=" * 78
THIN = "-" * 78


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def money(x: float, decimals: int = 0) -> str:
    sign = "-" if x < 0 else ""
    return "%s$%s" % (sign, ("{:,.%df}" % decimals).format(abs(x)))


def big_money(x: float) -> str:
    x = abs(x)
    if x >= 1e12:
        return "$%.2fT" % (x / 1e12)
    if x >= 1e9:
        return "$%.1fB" % (x / 1e9)
    return "$%.0fM" % (x / 1e6)


def pct(x: Optional[float], decimals: int = 1) -> str:
    if x is None:
        return "-"
    return ("%+." + str(decimals) + "f%%") % (x * 100)


def spark(values: List[float], width: int = 40) -> str:
    if not values:
        return ""
    if len(values) > width:
        step = len(values) / float(width)
        values = [values[int(i * step)] for i in range(width)]
    lo, hi = min(values), max(values)
    if hi - lo < 1e-9:
        return SPARK[3] * len(values)
    return "".join(SPARK[int((v - lo) / (hi - lo) * (len(SPARK) - 1))] for v in values)


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        raise SystemExit("\nInput closed - exiting.")


def pause() -> None:
    ask("\n(press Enter)")


def parse_number(text: str) -> Optional[float]:
    text = text.replace("$", "").replace(",", "").strip().lower()
    mult = 1.0
    if text.endswith("k"):
        mult, text = 1e3, text[:-1]
    elif text.endswith("m"):
        mult, text = 1e6, text[:-1]
    try:
        value = float(text) * mult
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def week_label(w: int) -> str:
    """Weeks before the game started are numbered 0, -1, -2..."""
    return "wk %d" % w


# ---------------------------------------------------------------------------
# Screens
# ---------------------------------------------------------------------------
class UI:
    def __init__(self, game: engine.Game):
        self.game = game

    @property
    def st(self):
        return self.game.state

    @property
    def view(self) -> PublicView:
        return PublicView(self.st)

    def header(self, title: str) -> None:
        print("\n" + LINE)
        print(title)
        print(LINE)

    def week_text(self) -> str:
        left = self.game.weeks_left()
        if left is None:
            return "Week %d" % self.st.week
        return "Week %d of %d" % (self.st.week, self.st.end_week)

    # -- market overview ----------------------------------------------------------
    def market_overview(self) -> None:
        v = self.view
        self.header("MARKET - %s" % self.week_text())
        print("%-5s %-20s %-15s %9s %7s %7s %6s %6s %-8s %s" % (
            "TICK", "COMPANY", "SECTOR", "PRICE", "1W", "12W", "P/E", "YIELD", "ANALYST", "RESULTS"))
        for t in v.tickers:
            info = v.company(t)
            _, counts = v.consensus(t)
            pe = v.pe(t)
            print("%-5s %-20s %-15s %9.2f %7s %7s %6s %5.1f%% %-8s wk %d" % (
                t, info["name"][:20], info["sector"][:15], v.price(t), pct(v.ret(t, 1)), pct(v.ret(t, 12), 0),
                "%.1f" % pe if pe else "n/a", v.dividend_yield(t) * 100,
                "%dB %dH %dS" % (counts["Buy"], counts["Hold"], counts["Sell"]) if sum(counts.values()) else "none",
                info["next_earnings"]))
        m = v.macro()
        print(THIN)
        print("Market Index %.1f (%s this week, %s since start)   Interest rate %.2f%%   Oil $%.0f   Survey %.1f" % (
            v.index_level(), pct(v.index_ret(1)), pct(self.st.index_level / self.st.start_index - 1),
            m["policy_rate"], m["oil"], m["pmi"]))
        print("Type 'info TICKER' for company research. ANALYST = number of Buy / Hold / Sell ratings.")

    # -- company research -------------------------------------------------------------
    def company_screen(self, t: str, acct: Optional[Account] = None) -> None:
        v = self.view
        if t not in v.tickers:
            print("Unknown ticker. Tickers: " + ", ".join(v.tickers))
            return
        info = v.company(t)
        self.header("%s (%s) - %s" % (info["name"], t, info["sector"]))
        print(info["description"])
        pe = v.pe(t)
        print("Price $%.2f   Market cap %s   P/E %s   Dividend $%.2f/quarter (%.1f%% yield)   Liquidity %s" % (
            v.price(t), big_money(info["market_cap"]), "%.1f" % pe if pe else "n/a", info["dividend_q"],
            v.dividend_yield(t) * 100, info["liquidity"]))
        print("Sector: %s (%d/5). %s" % (info["cyclicality"], info["cycle_score"], info["sector_blurb"]))
        if info["household_share"] is not None:
            sales = v.mana_sales(t)[-6:]
            print("Split company: household mana %.0f%% of profit, bulk mana %.0f%% (at the last results)." % (
                info["household_share"] * 100, (1 - info["household_share"]) * 100))
            if sales:
                print("Household Mana Sales vs a year ago: " + "  ".join(
                    "%s %s" % (week_label(w), pct(x)) for w, x in sales))
        print("Balance sheet: cash %s, debt %s.   Short interest %.1f%%, cost to borrow shares: %.1f%%/yr" % (
            big_money(info["cash"]), big_money(info["debt"]), info["short_interest"] * 100, info["borrow_fee"] * 100))
        print("CEO %s (since %s) - %s" % (info["ceo"], week_label(info["ceo_since"]),
                                          data.MANAGEMENT_STYLES[info["style"]]))
        hist = v.history(t, 52)
        print("\n52 weeks: %s  low $%.2f  high $%.2f  (%s)" % (spark(hist, 52), min(hist), max(hist),
                                                               pct(hist[-1] / hist[0] - 1)))

        earnings = v.earnings(t)[-4:]
        print("\nEarnings (next results in week %d):" % info["next_earnings"])
        if not earnings:
            print("  none reported yet")
        for e in earnings:
            print("  %-6s %-7s EPS $%.2f vs $%.2f expected (%s)  %s" % (
                e.quarter, week_label(e.week), e.eps, e.consensus, pct(e.surprise), e.guidance_text))
        g = v.eps_growth(t)
        if g is not None:
            print("  EPS growth vs a year ago: %s" % pct(g))

        target, counts = v.consensus(t)
        if not v.ratings(t):
            print("\nAnalysts: no firm covers it.")
        else:
            print("\nAnalysts (consensus target $%.0f, %s):" % (target, pct(target / v.price(t) - 1, 0)))
        for firm, (rating, tgt, week) in v.ratings(t).items():
            c, n, prec = v.analyst_record(firm)
            print("  %-22s %-4s target $%-7.0f (%s)   firm's record: %d/%d right" % (
                firm, rating, tgt, week_label(week), c, n))

        stories = v.storylines(t)
        if stories:
            print("\nOngoing:")
            for s in stories:
                print("  - " + s["label"])

        trades = v.insider_trades(t, 26)
        if trades:
            print("\nInsider filings (last 26 weeks):")
            for x in trades[-6:]:
                print("  %s: %s %s %s%s" % (week_label(x.week), x.who, "bought" if x.action == "buy" else "sold",
                                            big_money(x.value), " (pre-planned)" if x.planned else ""))

        bulletins = findings.bulletin_lines(v.news(4, t, ["findings"]))
        if bulletins:
            print("\nWeekly findings (last %d weeks):" % len(bulletins))
            for verdict, finds in bulletins:
                print("  " + verdict)
                for f in finds:
                    print("      " + f)
        items = [n for n in v.news(13, t) if n.kind not in ("rumor", "findings")]
        rumors = v.rumors(t)
        if items or rumors:
            print("\nRecent news (13 weeks):")
            for n in items[-10:]:
                print("  [%s] %s" % (week_label(n.week), n.headline))
            for r in rumors[-5:]:
                print("  [%s] RUMOR via %s (%.0f%% track record): %s (judged by wk %d)" % (
                    week_label(r["week"]), r["outlet"], r["precision"] * 100, r["headline"], r["deadline"]))
        if acct:
            self._position_line(acct, t)

    def _position_line(self, acct: Account, t: str) -> None:
        p = self.view.price(t)
        if t in acct.longs:
            sh = acct.longs[t]
            basis = acct.cost_basis.get(t, p)
            print("\nYou own %.2f shares (avg cost $%.2f): worth %s, P/L %s" % (
                sh, basis, money(sh * p), money(sh * (p - basis))))
        if t in acct.shorts:
            sh = acct.shorts[t]
            basis = acct.short_basis.get(t, p)
            print("\nYou are short %.2f shares (sold at $%.2f): P/L %s" % (sh, basis, money(sh * (basis - p))))

    # -- news ---------------------------------------------------------------------------
    def news_screen(self, weeks: int = 1, ticker: Optional[str] = None) -> None:
        v = self.view
        title = "NEWS - this week" if weeks == 1 else "NEWS - last %d weeks" % weeks
        self.header(title + (" - %s" % ticker if ticker else ""))
        items = v.news(weeks, ticker)
        sections = [
            ("ECONOMY", ["macro"]), ("COMPANY NEWS", ["event", "corporate"]), ("EARNINGS", ["earnings"]),
            ("ANALYSTS", ["analyst"]), ("INSIDER FILINGS", ["insider"]),
        ]
        shown = False
        for title, kinds in sections:
            sel = [n for n in items if n.kind in kinds]
            if not sel:
                continue
            shown = True
            print("\n" + title)
            for n in sel:
                when = "" if weeks == 1 else "[wk %d] " % n.week
                print("  %s%s" % (when, n.headline))
        bulletins = [n for n in items if n.kind == "findings"]
        if bulletins:
            shown = True
            print("\nWEEKLY FINDINGS")
            for verdict, finds in findings.bulletin_lines(bulletins):
                print("  " + verdict)
                for f in finds:
                    print("      " + f)
        rumors = [n for n in items if n.kind == "rumor"]
        if rumors:
            shown = True
            print("\nRUMORS (unconfirmed - check each outlet's track record)")
            for n in rumors:
                _, _, prec = v.outlet_record(n.source)
                when = "" if weeks == 1 else "[wk %d] " % n.week
                r = v.rumor(n.ref)
                by = " (judged by wk %d)" % r["deadline"] if r and not r["resolved"] else ""
                print("  %s%-12s (%2.0f%% right) %s%s" % (when, n.source, prec * 100, n.headline, by))
        if not shown:
            print("Quiet week - no news.")

    def calendar_screen(self) -> None:
        self.header("CALENDAR - upcoming known dates")
        for week, t, what in self.view.calendar(13):
            if week < self.st.week:
                continue
            print("  week %-4d %-5s %s" % (week, t, what))
        print("\nOther events (lawsuit rulings, investigations, deals) can happen at any time.")

    def economy_screen(self) -> None:
        m = self.view.macro()
        self.header("ECONOMY")
        print("Interest rate: %.2f%%   Next Central Bank decision: week %d (markets expect %.2f%%)" % (
            m["policy_rate"], m["next_cb_week"], m["cb_expectation"]))
        print("  Higher rates: utilities and fast-growing companies suffer, banks earn more, T-bills pay more.")
        print("\nGrowth (GDP, annualised): latest %.1f%%  next report week %d" % (m["gdp"] * 100, m["next_data_week"]))
        print("  " + "  ".join("%.1f%%" % (g * 100) for _, g in m["gdp_history"][-8:]))
        print("Inflation: latest %.1f%%" % (m["inflation"] * 100))
        print("  " + "  ".join("%.1f%%" % (x * 100) for _, x in m["inflation_history"][-8:]))
        print("\nBusiness survey (PMI): latest %.1f  next week %d   (above 50 = businesses expect growth)" % (
            m["pmi"], m["next_pmi_week"]))
        print("  " + "  ".join("%.1f" % x for _, x in m["pmi_history"][-8:]))
        print("  The survey tends to turn before GDP does.")
        oil = m["oil_history"]
        if oil:
            print("\nOil: $%.0f   52 weeks %s  low $%.0f high $%.0f" % (oil[-1], spark(oil, 52), min(oil), max(oil)))
            print("  Expensive oil helps energy producers and hurts carmakers and retailers.")
        idx = self.st.index_history[-52:]
        print("\nMarket Index: %.1f   52 weeks %s" % (self.st.index_level, spark(idx, 52)))

    def sources_screen(self) -> None:
        v = self.view
        self.header("SOURCES & TRACK RECORDS")
        print("News outlets - a rumor counts as right if what it claimed turned out to be true. A rumor")
        print("about a dated event (results, a trial, a verdict) is judged on that date; any other rumor")
        print("that has not come true within %d weeks counts as wrong.\n" % news.RUMOR_HORIZON)
        for outlet, cfg in data.OUTLETS.items():
            c, n, prec = v.outlet_record(outlet)
            print("  %-12s %3d of %3d rumors right (%2.0f%%)  %s" % (outlet, c, n, c * 100.0 / max(1, n),
                                                                  cfg["description"]))
        print("\nAnalyst firms - a call counts as right if the stock beat (Buy), lagged (Sell) or roughly")
        print("matched (Hold) the market over the next 13 weeks.\n")
        for firm, cfg in data.ANALYST_FIRMS.items():
            c, n, prec = v.analyst_record(firm)
            print("  %-22s %3d of %3d calls right (%2.0f%%)  %s" % (firm, c, n, c * 100.0 / max(1, n), cfg["description"]))
        print("\nInsider filings: pre-planned sales are routine. Discretionary trades by executives can be telling.")

    def leaderboard(self, final: bool = False) -> None:
        self.header("FINAL STANDINGS" if final else "LEADERBOARD")
        idx_ret = self.st.index_level / self.st.start_index - 1
        rows = []
        for a in self.st.accounts:
            eq = accounts.equity(self.st, a)
            rows.append((eq, a))
        rows.sort(key=lambda r: -r[0])
        for i, (eq, a) in enumerate(rows, 1):
            ret = eq / a.starting_cash - 1
            tag = " (AI)" if a.is_ai else (" (chatbot)" if a.chatbot else "")
            note = " BANKRUPT" if a.bankrupt else ""
            print("  %d. %-26s %14s  %8s%s" % (i, a.name + tag, money(eq), pct(ret), note))
        print("  %-29s %14s  %8s" % ("   Market Index (benchmark)", "", pct(idx_ret)))

    def rivals_screen(self) -> None:
        self.leaderboard()
        descriptions = {
            "value": "Buys stocks that look cheap against their earnings; follows insider buying and the best analysts.",
            "momentum": "Backs companies that keep beating expectations; uses stop-losses.",
            "event": "Trades earnings surprises, over-reactions, insider buying, credible rumors and table talk.",
            "macro": "Reads the business survey, interest rates and oil to rotate between sectors.",
        }
        for a in self.game.ai_funds():
            v = self.view
            print("\n%s - %s" % (a.name, descriptions.get(a.strategy, "")))
            eq = max(1.0, accounts.equity(self.st, a))
            holdings = sorted(((sh * v.price(t), t) for t, sh in a.longs.items()), reverse=True)[:4]
            shorts = sorted(((sh * v.price(t), t) for t, sh in a.shorts.items()), reverse=True)[:3]
            parts = ["%s %.0f%%" % (t, val / eq * 100) for val, t in holdings]
            parts += ["short %s %.0f%%" % (t, val / eq * 100) for val, t in shorts]
            if a.index_units:
                parts.append("Index %.0f%%" % (accounts.index_value(self.st, a) / eq * 100))
            print("  Holdings: " + (", ".join(parts) if parts else "cash/T-bills"))
            for line in a.log[-3:]:
                print("  " + line)

    # -- portfolio -------------------------------------------------------------------------
    def portfolio(self, a: Account) -> None:
        st, v = self.st, self.view
        self.header("PORTFOLIO - %s" % a.name)
        eq = accounts.equity(st, a)
        if a.longs or a.shorts:
            print("%-6s %10s %10s %10s %12s %12s %7s" % ("", "SHARES", "COST", "PRICE", "VALUE", "P/L", "WEIGHT"))
        for t, sh in sorted(a.longs.items()):
            p = v.price(t)
            basis = a.cost_basis.get(t, p)
            print("%-6s %10.2f %10.2f %10.2f %12s %12s %6.1f%%" % (t, sh, basis, p, money(sh * p), money(sh * (p - basis)),
                                                                   sh * p / max(eq, 1) * 100))
        for t, sh in sorted(a.shorts.items()):
            p = v.price(t)
            basis = a.short_basis.get(t, p)
            print("%-6s %10.2f %10.2f %10.2f %12s %12s %6.1f%%  SHORT" % (
                t, -sh, basis, p, money(-sh * p), money(sh * (basis - p)), -sh * p / max(eq, 1) * 100))
        if a.index_units:
            val = accounts.index_value(st, a)
            print("Market Index fund: %s (P/L %s)" % (money(val), money(val - a.index_units * a.index_basis)))
        if a.tbills:
            print("T-bills: %s (paying %.2f%%/yr)" % (money(a.tbills), st.macro.policy_rate))
        if a.qs_units:
            print("%s: %s (not counted in net worth)" % (quantum.NAME, quantum.status(a)))
        print(THIN)
        if a.cash >= 0:
            print("Cash: %s (earns nothing - park it in T-bills)" % money(a.cash))
        else:
            print("Margin loan: %s at %.2f%%/yr" % (money(-a.cash), st.macro.policy_rate + accounts.MARGIN_SPREAD * 100))
        gross = accounts.gross_exposure(st, a)
        print("Net worth: %s (%s since start)" % (money(eq), pct(eq / a.starting_cash - 1)))
        print("Exposure: %s = %.2fx your net worth (max %.1fx). Buying power: %s" % (
            money(gross), gross / max(eq, 1), accounts.MAX_GROSS_LEVERAGE, money(accounts.buying_power(st, a))))
        ratio = accounts.margin_ratio(st, a)
        if ratio < 0.3:
            print("!! MARGIN WARNING: net worth is only %.0f%% of exposure. Below %.0f%% you will be force-sold."
                  % (ratio * 100, accounts.MAINTENANCE_MARGIN * 100))
        hist = a.net_worth_history
        if len(hist) > 2:
            print("Net worth history: %s" % spark(hist, 52))

    # -- trading -----------------------------------------------------------------------------
    def _ticker(self, text: str = "") -> Optional[str]:
        t = (text or ask("Ticker (e.g. TECH): ")).upper()
        if t not in self.st.companies:
            print("Unknown ticker. Tickers: " + ", ".join(self.st.companies))
            return None
        return t

    def trade(self, a: Account, action: str, t: str = "", amount: str = "") -> None:
        st = self.st
        if action in ("buy", "short"):
            t = self._ticker(t)
            if not t:
                return
            c = st.companies[t]
            bp = accounts.buying_power(st, a)
            if not amount:
                print("%s at $%.2f. Buying power %s (cash %s)." % (c.name, c.price, money(bp), money(a.cash)))
                amount = ask("How many dollars to %s? (number, or 'max') " % action)
            dollars = bp if amount.lower() == "max" else parse_number(amount)
            if dollars is None or dollars <= 0:
                print("Invalid amount.")
                return
            cost = accounts.trade_cost(c, dollars)
            if dollars > a.cash and action == "buy" and dollars <= bp:
                print("Note: %s of this is borrowed on margin." % money(dollars - max(0.0, a.cash)))
            ok, msg = (accounts.buy if action == "buy" else accounts.short)(st, a, t, dollars)
            print(msg + ("   (trading cost %.2f%%)" % (cost * 100) if ok else ""))
        elif action in ("sell", "cover"):
            book = a.longs if action == "sell" else a.shorts
            if not book:
                print("You have no %s positions." % ("long" if action == "sell" else "short"))
                return
            if not t:
                print("Positions: " + ", ".join("%s %.2f sh" % (k, s) for k, s in book.items()))
            t = self._ticker(t)
            if not t:
                return
            held = book.get(t, 0.0)
            if held <= 0:
                print("You have no %s position in %s." % ("long" if action == "sell" else "short", t))
                return
            p = st.companies[t].price
            if not amount:
                amount = ask("%.2f shares (%s). How much to %s? (dollars, 'all', or e.g. '50%%') " % (
                    held, money(held * p), action))
            amount = amount.lower()
            if amount == "all":
                shares = held
            elif amount.endswith("%"):
                frac = parse_number(amount[:-1])
                shares = held * frac / 100 if frac else None
            else:
                dollars = parse_number(amount)
                shares = dollars / p if dollars else None
            if not shares or shares <= 0:
                print("Invalid amount.")
                return
            ok, msg = (accounts.sell if action == "sell" else accounts.cover)(st, a, t, min(shares, held))
            print(msg)

    def cash_menu(self, a: Account) -> None:
        st = self.st
        print("\nMarket Index fund: owns every company by size; costs 0.05%% to trade. You hold %s." % money(
            accounts.index_value(st, a)))
        print("T-bills: government bills paying the interest rate (%.2f%%/yr) every week. You hold %s." % (
            st.macro.policy_rate, money(a.tbills)))
        print("  1 Buy index fund   2 Sell index fund   3 Buy T-bills   4 Sell T-bills   0 Back")
        choice = ask("> ")
        if choice not in ("1", "2", "3", "4"):
            return
        amount = ask("Dollars (or 'all'): ").lower()
        if amount == "all":
            dollars = {"1": accounts.buying_power(st, a), "2": accounts.index_value(st, a),
                       "3": max(0.0, a.cash), "4": a.tbills}[choice]
        else:
            dollars = parse_number(amount)
        if dollars is None:
            print("Invalid amount.")
            return
        fn = {"1": accounts.buy_index, "2": accounts.sell_index, "3": accounts.buy_tbills, "4": accounts.sell_tbills}[choice]
        ok, msg = fn(st, a, dollars)
        print(msg)

    def quantum_menu(self, a: Account, amount: str = "") -> None:
        print("\n%s: $%s a unit, cash only. It can NEVER be sold and does NOT count in your net worth."
              % (quantum.NAME, "{:,.0f}".format(quantum.PRICE)))
        print("Every week a coin flip: heads it GIVES you cash, tails it EATS cash, the current rate x $1,000")
        print("per unit. Both rates start at 2%; each time a side fires it rises 0.2-0.5%, up to 10%.")
        print("An eat can push you onto margin, into a margin call, or into bankruptcy.")
        if a.qs_units:
            print("You hold " + quantum.status(a))
        else:
            print("You hold none. Your rates: give %.1f%% / eat %.1f%%" % (a.qs_give * 100, a.qs_eat * 100))
        text = amount or ask("Units to buy (Enter to go back): ")
        if not text:
            return
        units = parse_number(text)
        if units is None:
            print("Invalid amount.")
            return
        if ask("Buy %s unit(s) for %s, for good? (y/n) " % (text, money(units * quantum.PRICE))).lower() != "y":
            return
        ok, msg = quantum.buy(self.st, a, units)
        print(msg)

    # -- turn -------------------------------------------------------------------------------------
    def turn_header(self, a: Account) -> None:
        eq = accounts.equity(self.st, a)
        print("\n" + "#" * 78)
        print("%s - %s   Net worth %s (%s)   Cash %s   Buying power %s" % (
            self.week_text(), a.name, money(eq), pct(eq / a.starting_cash - 1), money(a.cash),
            money(accounts.buying_power(self.st, a))))
        if a.qs_units:
            print(quantum.NAME + ": " + quantum.status(a))
        print("#" * 78)

    MENU = """
 1 Market overview     6 Buy stock       11 Economy & interest rates
 2 Company research    7 Sell stock      12 News sources & track records
 3 News this week      8 Short sell      13 Rivals & leaderboard
 4 News archive        9 Cover short     14 Save game
 5 Calendar           10 Index fund / T-bills   15 My portfolio
                      16 Quantum Singularity
 0 End turn            Shortcuts: buy TECH 5000 | sell TECH all | info TECH | help
                      'note TEXT' says something to the table
                      'chatbot' hands this seat to an AI chatbot via files"""

    def player_turn(self, a: Account) -> bool:
        """Returns False if the player wants to quit the game."""
        if a.bankrupt:
            print("\n%s is bankrupt and sits out." % a.name)
            return True
        self.turn_header(a)
        ratio = accounts.margin_ratio(self.st, a)
        if ratio < accounts.MAINTENANCE_MARGIN:
            print("!! MARGIN CALL: your net worth is %.0f%% of your exposure. Reduce positions or you will be"
                  " force-sold at the end of the week." % (ratio * 100))
        print(self.MENU)
        while True:
            cmd = ask("\n%s (m = menu, 0 = end turn)> " % a.name)
            parts = cmd.split()
            if not parts or parts[0].lower() in ("m", "menu"):
                print(self.MENU)
                continue
            word = parts[0].lower()
            if word in ("0", "end", "done"):
                if accounts.margin_ratio(self.st, a) < accounts.MAINTENANCE_MARGIN:
                    if ask("You are below the margin requirement and will be force-sold. End turn anyway? (y/n) ").lower() != "y":
                        continue
                return True
            elif word == "1":
                self.market_overview()
            elif word in ("2", "info", "research"):
                t = parts[1] if len(parts) > 1 else ask("Ticker: ")
                self.company_screen(t.upper(), a)
            elif word == "3":
                self.news_screen(1)
            elif word == "4":
                t = ask("Ticker to filter by (Enter for all): ").upper() or None
                self.news_screen(8, t)
            elif word == "5":
                self.calendar_screen()
            elif word in ("6", "7", "8", "9", "buy", "sell", "short", "cover"):
                action = {"6": "buy", "7": "sell", "8": "short", "9": "cover"}.get(word, word)
                self.trade(a, action, parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else "")
            elif word == "10":
                self.cash_menu(a)
            elif word == "11":
                self.economy_screen()
            elif word == "12":
                self.sources_screen()
            elif word == "13":
                self.rivals_screen()
            elif word == "14":
                self.save_prompt()
            elif word in ("15", "portfolio", "p"):
                self.portfolio(a)
            elif word in ("16", "quantum"):
                self.quantum_menu(a, parts[1] if len(parts) > 1 else "")
            elif word == "note":
                text = cmd.split(None, 1)[1] if len(parts) > 1 else ask("Note to the table: ")
                news.add_chatter(self.st, a.name, text)
                print('%s says: "%s" (the other players and the funds will see it)' % (a.name, text.strip()))
            elif word in ("help", "h", "?"):
                print(HELP)
            elif word == "chatbot":
                if ask("Hand %s's seat to a chatbot (orders via files in %s/) from now on? (y/n) " % (
                        a.name, handoff_folder(a.name))).lower() == "y":
                    a.chatbot = True
                    return self.chatbot_turn(a)
            elif word in ("quit", "exit"):
                if ask("Quit without saving? (y/n) ").lower() == "y":
                    return False
            else:
                print("Unknown command. Type 'help' for instructions.")

    def chatbot_turn(self, a: Account) -> bool:
        """A seat played by an LLM: write its briefing files, then wait for orders.txt."""
        from . import handoff
        if a.bankrupt:
            print("\n%s is bankrupt and sits out." % a.name)
            return True
        handoff.clear_stale(self.st, a)
        handoff.write_turn(self, a)
        d = os.path.abspath(handoff.folder(a.name))
        print("\n" + "#" * 78)
        print("%s - %s's turn (chatbot)" % (self.week_text(), a.name))
        print("#" * 78)
        print("Briefing written to %s" % os.path.join(d, "turn.md"))
        print("Tell the chatbot it is week %d and to write orders.txt in that folder." % self.st.week)
        print("Waiting for orders... (Ctrl+C for options)")
        while True:
            try:
                status, lines, notes = handoff.try_orders(self.st, a)
                if status == "done":
                    print("\n%s's orders:" % a.name)
                    for line in lines:
                        print("  " + line)
                    for note in notes:
                        print('  %s says: "%s"' % (a.name, note))
                    return True
                if status == "rejected":
                    print("Orders rejected (details in results.md): " + "; ".join(lines))
                    print("Waiting for a corrected orders.txt...")
                time.sleep(1)
            except KeyboardInterrupt:
                print("\n1) Keep waiting  2) Skip %s's turn  3) Play this turn yourself  "
                      "4) Return the seat to a human for good  5) Save game  6) Quit" % a.name)
                choice = ask("> ")
                if choice == "2":
                    handoff.note_skipped(self.st, a)
                    return True
                if choice == "3":
                    return self.player_turn(a)
                if choice == "4":
                    a.chatbot = False
                    return self.player_turn(a)
                if choice == "5":
                    self.save_prompt()
                elif choice == "6":
                    if ask("Quit without saving? (y/n) ").lower() == "y":
                        return False
                print("Waiting for orders... (Ctrl+C for options)")

    def save_prompt(self) -> None:
        name = ask("Save file name (Enter for savegame.json): ") or "savegame.json"
        try:
            save_game(self.game, name)
            print("Saved to %s." % os.path.abspath(name))
        except OSError as e:
            print("Could not save: %s" % e)

    # -- week results -------------------------------------------------------------------------------
    def week_results(self, report: Dict, ai_notes: List[str]) -> None:
        st, v = self.st, self.view
        self.header("RESULTS - end of week %d" % (st.week - 1))
        print("Market Index %s this week." % pct(v.index_ret(1)))
        moves = sorted(((st.companies[t].price / p - 1, t) for t, p in report["old_prices"].items()), reverse=True)
        print("Top movers: " + ", ".join("%s %s" % (t, pct(m)) for m, t in moves[:3])
              + "  |  " + ", ".join("%s %s" % (t, pct(m)) for m, t in moves[-3:]))
        important = [n for n in report["news"] if n.kind in ("macro", "event", "earnings", "corporate")]
        if important:
            print("\nHeadlines:")
            for n in important[:14]:
                print("  - " + n.headline)
            if len(important) > 14:
                print("  ... and %d more (News menu)" % (len(important) - 14))
        for verdict, finds in findings.bulletin_lines(report["news"]):
            print("\n" + verdict)
            for f in finds:
                print("  - " + f)
        rumors = [n for n in report["news"] if n.kind == "rumor"]
        others = [n for n in report["news"] if n.kind in ("analyst", "insider")]
        if rumors or others:
            print("Also: %d rumors, %d analyst/insider items (News menu)." % (len(rumors), len(others)))
        if ai_notes:
            print("\nAI fund moves:")
            for note in ai_notes[:8]:
                print("  - " + note)
            if len(ai_notes) > 8:
                print("  ... %d more" % (len(ai_notes) - 8))
        for line in report["margin"]:
            print("!! " + line)
        for a in self.game.humans():
            hist = a.net_worth_history
            change = hist[-1] - hist[-2] if len(hist) >= 2 else 0.0
            notes = report["dividends"].get(a.name, [])
            print("\n%s: net worth %s (%s this week)%s" % (
                a.name, money(accounts.equity(st, a)), money(change), ("  " + "; ".join(notes)) if notes else ""))

    # -- main loop -----------------------------------------------------------------------------------
    def run(self) -> None:
        self.market_overview()
        self.news_screen(1)
        while not self.game.is_over():
            for a in self.game.humans():
                turn = self.chatbot_turn if a.chatbot else self.player_turn
                if not turn(a):
                    return
            ai_notes = []
            for fund in self.game.ai_funds():
                ai_notes.extend(ai.act(self.st, fund))
            report = self.game.step()
            self.week_results(report, ai_notes)
            if self.game.is_over():
                break
            if self.game.humans() and all(a.bankrupt for a in self.game.humans()):
                print("\nEveryone is bankrupt. Game over.")
                break
            pause()
        self.leaderboard(final=True)
        from . import handoff
        for a in self.game.humans():
            if a.chatbot:
                handoff.write_game_over(self, a)
        humans = sorted(self.game.humans(), key=lambda a: -accounts.equity(self.st, a))
        if humans:
            best = humans[0]
            beat = accounts.equity(self.st, best) / best.starting_cash > self.st.index_level / self.st.start_index
            print("\n%s finishes on top of the human players%s." % (
                best.name, " and beat the market" if beat else ", but did not beat the market index"))
        print("Thanks for playing!")


HELP = """
HOW THE MARKET WORKS
- Each company has real (hidden) earnings power and growth. The market only sees
  what is reported. Prices = what the market believes x a mood factor that drifts
  back to normal, so mispricings tend to close over weeks.
- Quarterly results reveal the truth. Beating expectations lifts the price, and the
  market is slow to fully adjust, so moves often keep going for a few weeks.
- Company stories play out over weeks: lawsuits end in verdicts, drug trials report on
  known dates, product launches get reviews and then sales figures, recalls can grow.
  The dollar amounts in headlines are the real costs.
- CEOs have reputations: disciplined managers buy back stock when it is cheap, empire
  builders overpay for acquisitions, visionaries spend on new products.
- Rumors leak before news. Some outlets are reliable, some are not: check track records
  (menu 12). Analysts and insider filings also carry information.
- The economy matters: the business survey turns before GDP does; interest rates move
  valuations; oil moves energy and car stocks.

FANTASY STOCKS
- OOTW (Out of This World Enterprises) is the lottery ticket: about 80% a year volatility.
  Every week it announces its 3 greatest findings and reprices at once, so you can't
  trade ahead of them. Nothing is hidden (rumors about it are made up, no analysts).
  Fair on average but skewed: usually small losses, rarely a jackpot. Worst week -33%.
- BLUE (Blue Energy Industries) is two businesses: bulk mana (guilds, cities; follows
  the economy and oil) and household mana (homes; defensive, but prone to crazes and
  scares). The split is shown at each set of results and moves with the news; if
  household takes over, the stock gets calmer. Crazes mostly fade; lasting shifts
  ("for good") stick. Household Mana Sales come out every 4 weeks.
- Quantum Singularity (menu 16; chatbots: `quantum buy N`): $1,000 a unit, never sellable, not in net worth. Each
  week a coin flip gives or eats cash at the current rate x $1,000 per unit. Both rates
  start at 2% and the side that fires rises 0.2-0.5%, up to 10%. Saves you or ruins you.

MONEY RULES
- Buy more than your cash and you borrow on margin (interest = rate + 2.5%).
- Total exposure is capped at 2x your net worth. Below 25% equity you get force-sold.
- Shorting: you pay dividends and a borrowing fee, which rises when many are short
  (including the other players and funds). T-bills pay the interest rate
  and must be paid for with cash (no margin).

COMMANDS: buy TICKER AMOUNT | sell TICKER all/AMOUNT/50% | short ... | cover ...
          quantum N | info TICKER | portfolio | quit"""


def new_game_setup() -> Optional[engine.Game]:
    print("\nNEW GAME")
    while True:
        n = ask("Number of players (1-4): ")
        if n.isdigit() and 1 <= int(n) <= 4:
            n = int(n)
            break
    names = []
    for i in range(n):
        while True:
            name = ask("Player %d name: " % (i + 1))
            if name and name not in names and not any(name == f for f, _ in engine.AI_FUNDS):
                names.append(name)
                break
            print("Please enter a unique name.")
    lengths = {"1": 52, "2": 104, "3": 156, "4": 0}
    choice = ask("Game length: 1) 1 year  2) 2 years  3) 3 years  4) endless  [2]: ") or "2"
    weeks = lengths.get(choice, 104)
    bots = []
    for name in names:
        if ask("Is %s played by an AI chatbot (e.g. Claude) through files? (y/N): " % name).lower() == "y":
            bots.append(name)
    with_ai = ask("Compete against the 4 AI hedge funds? (Y/n): ").lower() != "n"
    seed_text = ask("Random seed (Enter for random): ")
    seed = int(seed_text) if seed_text.isdigit() else None
    print("\nSimulating the market's recent history...")
    game = engine.new_game(names, weeks=weeks, seed=seed, ai=with_ai)
    for name in bots:
        game.state.account(name).chatbot = True
        print("%s will get its briefing in %s/ - give the chatbot access to that folder only."
              % (name, os.path.abspath(handoff_folder(name))))
    return game


def handoff_folder(name: str) -> str:
    from . import handoff
    return handoff.folder(name)


def main() -> None:
    print(LINE)
    print("INVESTMENT SIMULATOR")
    print(LINE)
    print("Start with $100,000 and try to beat the market - and the AI hedge funds.")
    while True:
        print("\n1) New game   2) Load game   3) How to play   4) Quit")
        choice = ask("> ")
        if choice == "1":
            game = new_game_setup()
            if game:
                UI(game).run()
            return
        if choice == "2":
            path = ask("Save file (Enter for savegame.json): ") or "savegame.json"
            try:
                game = load_game(path)
            except (OSError, ValueError, KeyError, TypeError) as e:
                print("Could not load %s: %s" % (path, e))
                continue
            except OldSaveError as e:
                print(e)
                continue
            UI(game).run()
            return
        if choice == "3":
            print(HELP)
        if choice == "4":
            return
