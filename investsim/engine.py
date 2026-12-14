"""Game setup and the weekly simulation step (no user interface here)."""
import math
import random
import re
from typing import Dict, List, Optional

from . import accounts, analysts, corporate, data, events, findings, market, news, quantum, segments
from .models import Account, Company, GameState, Macro

WARMUP_WEEKS = 70        # market history before the players arrive: enough for 52-week returns and year-on-year EPS
STARTING_CASH = 100000.0


def _to_lists(x):
    if isinstance(x, tuple):
        return [_to_lists(v) for v in x]
    return x


def _to_tuples(x):
    if isinstance(x, list):
        return tuple(_to_tuples(v) for v in x)
    return x


class Game:
    """Holds the state plus the random generator that drives it."""

    def __init__(self, state: GameState, rng: random.Random):
        self.state = state
        self.rng = rng

    # -- save support -------------------------------------------------------
    def capture_rng(self) -> None:
        self.state.rng_state = _to_lists(self.rng.getstate())

    @classmethod
    def from_state(cls, state: GameState) -> "Game":
        rng = random.Random()
        if state.rng_state:
            rng.setstate(_to_tuples(state.rng_state))
        return cls(state, rng)

    # -- helpers --------------------------------------------------------------
    def weeks_left(self) -> Optional[int]:
        """Turns left including this one (None = endless game)."""
        return self.state.end_week - self.state.week + 1 if self.state.end_week else None

    def is_over(self) -> bool:
        """Weeks run 1..end_week (the warm-up history has week numbers <= 0)."""
        return bool(self.state.end_week) and self.state.week > self.state.end_week

    def humans(self) -> List[Account]:
        return [a for a in self.state.accounts if not a.is_ai]

    def ai_funds(self) -> List[Account]:
        return [a for a in self.state.accounts if a.is_ai]

    # -- the weekly step --------------------------------------------------------
    def step(self) -> Dict:
        """Advance the world one week. Returns a summary for the UI."""
        st, rng = self.state, self.rng
        st.week += 1
        news_start = len(st.news)
        old_prices = {t: c.price for t, c in st.companies.items()}

        market.step_macro(st, rng)
        macro_releases(st, rng)

        shock = market.market_shock(st, rng)
        sector_shocks = {s: rng.gauss(0, 0.001 if cfg.get("weekly_findings") else 0.008)
                         for s, cfg in data.SECTORS.items()}
        for c in st.companies.values():
            market.step_company(st, c, shock, sector_shocks[c.sector], rng)
            if segments.active(c):
                segments.step(st, c, rng)
            if findings.has_findings(c):
                c.core_eps = c.perceived_core_eps     # nothing hidden: the truth is what it announces
            market.update_price(c, st.macro)

        for c in st.companies.values():
            if c.next_earnings_week - st.week == 3:
                corporate.plan_dividend(st, c, rng)
        corporate.execute_planned(st, rng)
        events.advance_storylines(st, rng)
        events.spawn_storylines(st, rng)
        findings.weekly_bulletin(st, rng)
        segments.weekly_news(st, rng)
        segments.releases(st, rng)

        dividends = {}
        reported = set()
        for c in st.companies.values():
            if st.week >= c.next_earnings_week:
                corporate.report_earnings(st, c, rng)
                dividends[c.ticker] = corporate.pay_dividend(st, c)
                reported.add(c.ticker)
        corporate.insider_activity(st, rng)

        for c in st.companies.values():
            market.update_price(c, st.macro)
            findings.enforce_worst_week(c, st.macro, old_prices[c.ticker])
            c.price_history.append(c.price)
            c.price_history = c.price_history[-156:]

        analysts.update_ratings(st, rng, reported)
        analysts.grade_calls(st)
        news.generate_rumors(st, rng)
        news.expire_rumors(st)
        for c in st.companies.values():      # a rumor can nudge the price after the close was recorded
            if findings.has_findings(c):
                findings.enforce_worst_week(c, st.macro, old_prices[c.ticker])
                c.price_history[-1] = c.price
        market.update_index(st, old_prices, dividends)
        update_short_interest(st)
        st.index_history = st.index_history[-160:]

        margin_notes = []
        dividend_notes = {}
        for a in st.accounts:
            if a.bankrupt:
                a.net_worth_history.append(0.0)
                continue
            dividend_notes[a.name] = accounts.weekly_accrual(st, a, dividends)
            qs_note = quantum.flip(st, a, rng)
            if qs_note:
                dividend_notes[a.name].append(qs_note)
            margin_notes.extend(accounts.enforce_margin(st, a))
            a.net_worth_history.append(accounts.equity(st, a))

        new_items = st.news[news_start:]
        news.prune(st)
        return {"news": new_items, "old_prices": old_prices, "margin": margin_notes,
                "dividends": dividend_notes}


def update_short_interest(st: GameState) -> None:
    """Short sellers pile into falling stocks, short-seller attacks and stocks the
    players and funds are shorting, and drift out again when the reasons fade.
    The borrow fee follows."""
    crowd = {t: 0 for t in st.companies}
    for a in st.accounts:
        if a.bankrupt:
            continue
        eq = max(1.0, accounts.equity(st, a))
        for t, sh in a.shorts.items():
            if sh * st.companies[t].price >= 0.02 * eq:
                crowd[t] += 1
    attacked = {s.ticker for s in st.storylines if s.active and s.kind == "short_report"}
    for t, c in st.companies.items():
        h = c.price_history
        drop = max(0.0, 1.0 - h[-1] / h[-14]) if len(h) >= 14 else 0.0
        target = 0.02 + 0.35 * drop + 0.03 * crowd[t] + (0.08 if t in attacked else 0.0)
        c.short_interest = market.clamp(c.short_interest + 0.25 * (target - c.short_interest), 0.005, 0.5)
        c.borrow_fee = market.borrow_fee_for(c.short_interest)


# ---------------------------------------------------------------------------
# Macro news: data releases, central bank meetings, oil shocks
# ---------------------------------------------------------------------------
def policy_rule(gdp: float, inflation: float) -> float:
    return market.clamp(2.0 + 1.5 * (inflation * 100 - 2.0) + 0.5 * (gdp * 100 - 2.0), 0.25, 9.0)


def _next_rate(current: float, target: float) -> float:
    step = market.clamp(target - current, -0.5, 0.5)
    return round((current + step) * 4) / 4.0


def public_growth(m: Macro) -> float:
    """The market's read of growth: the last GDP figure, updated by the business
    survey (which leads GDP). PMI 50 ~ 2% growth, each point ~0.3%."""
    return 0.5 * m.reported_gdp + 0.5 * (0.02 + (m.pmi - 50.0) / 350.0)


def update_rate_expectation(m: Macro) -> None:
    """Markets guess the next decision from public data plus what the bank's last
    decision revealed about its own (better) information."""
    target = policy_rule(public_growth(m), m.reported_inflation) + m.cb_lean
    # Priced as odds, not a single call: e.g. 3.12% = a cut is about half priced in
    m.cb_expectation = round(m.policy_rate + market.clamp(target - m.policy_rate, -0.5, 0.5), 2)


def macro_releases(st: GameState, rng: random.Random) -> None:
    m = st.macro
    if st.week >= m.next_data_week:
        expected_gdp, expected_infl = m.reported_gdp, m.reported_inflation
        m.reported_gdp = m.gdp_growth + rng.gauss(0, 0.004)
        m.reported_inflation = m.inflation + rng.gauss(0, 0.0015)
        m.gdp_history.append([st.week, m.reported_gdp])
        m.inflation_history.append([st.week, m.reported_inflation])
        m.gdp_history = m.gdp_history[-30:]
        m.inflation_history = m.inflation_history[-30:]
        tone = 1 if m.reported_gdp > expected_gdp else -1
        news.post(st, "macro", None, "Economy grew at an annualised %.1f%% (previous %.1f%%); inflation %.1f%% (previous %.1f%%)"
                  % (m.reported_gdp * 100, expected_gdp * 100, m.reported_inflation * 100, expected_infl * 100),
                  "Statistics Bureau", tone)
        m.cb_lean *= 0.5                 # fresh data replaces what was inferred
        update_rate_expectation(m)
        m.next_data_week = st.week + 4

    if st.week >= m.next_pmi_week:
        # Business survey: reflects where the economy is HEADING (the regime), so it
        # leads the GDP numbers. The market only half pays attention to it.
        old_pmi = m.pmi
        target = market.REGIMES[m.regime]["gdp"]
        m.pmi = 50 + 2.5 * (target * 100 - 2) + 1.0 * (m.gdp_growth * 100 - 2) + rng.gauss(0, 1.2)
        m.pmi_history.append([st.week, m.pmi])
        m.pmi_history = m.pmi_history[-30:]
        word = "expanding" if m.pmi >= 50 else "contracting"
        news.post(st, "macro", None, "Business survey: %.1f (previous %.1f) - purchasing managers see activity %s"
                  % (m.pmi, old_pmi, word), "Purchasing Managers' Survey", 1 if m.pmi > old_pmi else -1)
        # Investors get more nervous as surveys weaken, but only adjust gradually
        target_premium = market.EQUITY_RISK_PREMIUM + 0.0006 * market.clamp(50 - m.pmi, -4, 10)
        m.risk_premium += 0.35 * (target_premium - m.risk_premium)
        for c in st.companies.values():
            c.sentiment += (m.pmi - old_pmi) * 0.002 * (data.SECTORS[c.sector]["cycle_score"] - 2) / 2
        update_rate_expectation(m)
        m.next_pmi_week = st.week + 4

    if st.week >= m.next_cb_week:
        old = m.policy_rate
        # The bank sees the economy better than the public, but not perfectly
        cb_target = policy_rule(0.5 * m.gdp_growth + 0.5 * public_growth(m),
                                0.5 * m.inflation + 0.5 * m.reported_inflation)
        new = _next_rate(old, cb_target)
        surprise = new - m.cb_expectation
        m.policy_rate = new
        m.rate_history.append([st.week, new])
        m.rate_history = m.rate_history[-30:]
        if new > old:
            verb = "raises interest rates to %.2f%%" % new
        elif new < old:
            verb = "cuts interest rates to %.2f%%" % new
        else:
            verb = "holds interest rates at %.2f%%" % new
        exp_text = "as expected" if abs(surprise) < 0.05 else "markets had priced %.2f%%" % m.cb_expectation
        news.post(st, "macro", None, "%s %s (%s)" % (data.CENTRAL_BANK.capitalize(), verb, exp_text), "Central Bank",
                  -1 if new > old else (1 if new < old else 0))
        if abs(surprise) > 0.01:
            for c in st.companies.values():
                c.sentiment -= surprise * 0.06 * c.market_beta
        m.next_cb_week = st.week + 6
        public_target = policy_rule(public_growth(m), m.reported_inflation)
        m.cb_lean = market.clamp(cb_target - public_target, -1.0, 1.0)
        update_rate_expectation(m)

    if rng.random() < 1 / 45:
        jump = rng.uniform(0.10, 0.22) * rng.choice([1, -1])
        m.oil *= 1 + jump
        if jump > 0:
            text = "%s cuts output; oil jumps %.0f%% to $%.0f" % (data.OIL_CARTEL.capitalize(), jump * 100, m.oil)
        else:
            text = "Oil plunges %.0f%% to $%.0f as %s floods the market" % (-jump * 100, m.oil, data.OIL_CARTEL)
        news.post(st, "macro", None, text, "Commodities desk", 0)


# ---------------------------------------------------------------------------
# New game
# ---------------------------------------------------------------------------
AI_FUNDS = [
    ("Granite Value Partners", "value"),
    ("Velocity Capital", "momentum"),
    ("Catalyst Event Fund", "event"),
    ("Atlas Macro", "macro"),
]


def _make_company(spec: dict, macro: Macro, rng: random.Random) -> Company:
    cap = spec["price"] * spec["shares"]
    base_growth = spec["base_growth"] + rng.gauss(0, 0.015)   # HIDDEN per-game variation
    c = Company(
        ticker=spec["ticker"], name=spec["name"], sector=spec["sector"], description=spec["description"],
        liquidity=spec["liquidity"], shares=spec["shares"], price=spec["price"],
        core_eps=1.0, base_growth=base_growth, growth_boost=0.0, accounting_inflation=0.0,
        perceived_core_eps=1.0, perceived_growth=spec["base_growth"], sentiment=0.0,
        econ_beta=spec["econ_beta"], oil_beta=spec["oil_beta"], rate_beta=spec["rate_beta"],
        market_beta=spec["market_beta"], idio_vol=spec["idio_vol"], eps_vol=spec["eps_vol"], risk=spec["risk"],
        cash=spec["cash_frac"] * cap, debt=spec["debt_frac"] * cap, dividend_q=0.0, payout=spec["payout"],
        reinvest=market.clamp(spec["base_growth"] / market.RETURN_ON_EQUITY, 0.05, 0.7),
        management=None, next_earnings_week=0,
        products=list(spec["products"]), rivals=list(spec["rivals"]),
    )
    if data.SECTORS[spec["sector"]].get("weekly_findings"):
        c.base_growth = spec["base_growth"]   # nothing hidden
        c.reinvest = 1.0                      # every penny goes back into expeditions
    segments.init(c)
    return c


def data_price(ticker: str) -> float:
    return next(spec["price"] for spec in data.COMPANIES if spec["ticker"] == ticker)


def rebase_start_price(st: GameState, c: Company, price: float) -> None:
    """Split (or reverse-split) the stock so the players start at its listed price.
    A stock wanders during the warm-up; returns and market value are unchanged,
    only the number of shares and every per-share figure."""
    k = price / c.price
    c.shares /= k
    c.price *= k
    c.price_history = [p * k for p in c.price_history]
    c.core_eps *= k
    c.perceived_core_eps *= k
    c.reported_cores = [x * k for x in c.reported_cores]
    c.dividend_q *= k
    for e in c.earnings:
        e.eps *= k
        e.consensus *= k
        e.dividend *= k
    for r in st.ratings.get(c.ticker, {}).values():     # analysts' price targets
        r[1] = round(r[1] * k, 2)
    for call in st.analyst_calls:
        if call.ticker == c.ticker:
            call.target *= k
            call.price *= k
    for n in st.news:          # per-share dollar figures in its old earnings and analyst headlines
        if n.ticker == c.ticker and n.kind == "earnings":
            n.headline = re.sub(r"\$(\d+\.\d\d)", lambda m: "$%.2f" % (float(m.group(1)) * k), n.headline)
        if n.ticker == c.ticker and n.kind == "analyst":
            n.headline = re.sub(r"target \$(\d+)", lambda m: "target $%.0f" % (float(m.group(1)) * k), n.headline)


def new_game(player_names: List[str], weeks: int = 104, seed: Optional[int] = None, ai: bool = True) -> Game:
    seed = seed if seed is not None else random.randrange(1, 10 ** 9)
    rng = random.Random(seed)
    start = 1 - WARMUP_WEEKS          # after the warm-up the players start in week 1
    regime = rng.choices(list(market.REGIMES), weights=[0.5, 0.2, 0.1, 0.2])[0]
    reg = market.REGIMES[regime]
    macro = Macro(regime=regime, regime_weeks=0, gdp_growth=reg["gdp"], inflation=reg["infl"], policy_rate=3.5,
                  oil=80.0, reported_gdp=reg["gdp"], reported_inflation=reg["infl"], next_cb_week=start + 3,
                  next_data_week=start + 2, cb_expectation=3.5, next_pmi_week=start + 4,
                  sector_demand={s: rng.gauss(0, 0.015) for s in data.SECTORS})
    macro.policy_rate = _next_rate(3.5, policy_rule(macro.gdp_growth, macro.inflation))
    macro.cb_expectation = macro.policy_rate
    st = GameState(week=start, end_week=weeks, seed=seed, companies={}, macro=macro)
    game = Game(st, rng)

    for spec in data.COMPANIES:
        c = _make_company(spec, macro, rng)
        c.next_earnings_week = start + rng.randint(2, 14)
        c.management = events.new_management(st, rng)
        # Solve for the earnings level that justifies today's price
        c.perceived_core_eps = 1.0
        unit = market.fair_value(c, macro) - (c.cash - c.debt) / c.shares
        c.perceived_core_eps = (spec["price"] - (c.cash - c.debt) / c.shares) / max(unit, 0.01)
        c.core_eps = c.perceived_core_eps * math.exp(rng.gauss(0, 0.03))
        c.dividend_q = round(c.payout * market.reported_eps_annual(c, macro) / 4.0, 2)
        c.reported_cores = [c.perceived_core_eps]
        market.update_price(c, macro)
        c.price_history = [c.price]
        st.companies[c.ticker] = c

    news.init_outlets(st, rng)
    analysts.init_ratings(st, rng)
    st.index_history = [st.index_level]

    # Let the market run for a while so there is history, earnings and track records
    for _ in range(WARMUP_WEEKS):
        game.step()

    for c in st.companies.values():
        if findings.has_findings(c):
            rebase_start_price(st, c, data_price(c.ticker))
        if segments.active(c):     # the players start from its listed price and mix
            rebase_start_price(st, c, data_price(c.ticker))
            segments.rebase_mix(c, data.SEGMENTS[c.ticker]["share"])

    for name in player_names:
        st.accounts.append(Account(name=name, cash=STARTING_CASH, starting_cash=STARTING_CASH,
                                   net_worth_history=[STARTING_CASH]))
    if ai:
        for name, strategy in AI_FUNDS:
            st.accounts.append(Account(name=name, is_ai=True, strategy=strategy, cash=STARTING_CASH,
                                       starting_cash=STARTING_CASH, net_worth_history=[STARTING_CASH]))
    st.start_week = st.week
    st.start_index = st.index_level
    return game
