"""Company-side behaviour: quarterly earnings, guidance, dividends, management
decisions (buybacks, acquisitions, share sales, cost cuts, expansion, firing
the CEO) and insider trading.

Management knows the TRUE value of its company, so its actions carry real
information: a disciplined CEO buys back stock when it is cheap, insiders buy
before good news, and a dishonest one may dress up a bad quarter.
"""
import math
import random

from . import data, segments
from .events import (kick, market_cap, money, new_management, pay, start_ceo_departure, start_integration,
                     start_product_launch)
from .market import (clamp, cyclical_growth, interest_rate_on_debt, macro_multiplier, reported_eps_annual,
                     reprice, true_growth, true_value)
from .models import Company, GameState, InsiderTrade, PlannedAction
from .news import earnings_fact, post, resolve_fact

QUARTERS = ["Q1", "Q2", "Q3", "Q4"]
TARGET_ADJECTIVES = ["Apex", "Northwind", "Silverline", "Bright", "Keystone", "Pioneer", "Redwood", "Summit Peak",
                     "Clearpath", "Harborview", "Ironwood", "Lumen"]
TARGET_NOUNS = {
    "Software": ["Analytics", "Security", "Cloud"], "Semiconductors": ["Photonics", "Microdevices"],
    "Pharmaceuticals": ["Biosciences", "Therapeutics"], "Energy": ["Resources", "Midstream"],
    "Automotive": ["Battery Systems", "Mobility"], "Consumer Electronics": ["Audio", "Wearables"],
    "Banking": ["Payments", "Asset Management"], "Retail": ["Outfitters", "Online"],
    "Utilities": ["Renewables", "Water"], "Industrials": ["Robotics", "Aerospace"],
    "Mana Extraction": ["Ley Works", "Crystal Company", "Hearthware"],
}


# ---------------------------------------------------------------------------
# Earnings
# ---------------------------------------------------------------------------
def _operating_mult(c: Company, state: GameState) -> float:
    disrupted = c.disruption_hit if c.disruption_weeks > 0 else 0.0
    return macro_multiplier(c, state.macro) * (1.0 - disrupted)


def consensus_annual(state: GameState, c: Company) -> float:
    """Analysts' expected annualised EPS for the coming report (public)."""
    interest = c.debt * interest_rate_on_debt(state.macro) / c.shares
    return c.perceived_core_eps * _operating_mult(c, state) - interest


def projected_surprise(state: GameState, c: Company) -> float:
    """HIDDEN: how the next report would compare with expectations if reported today."""
    cons = consensus_annual(state, c)
    actual = reported_eps_annual(c, state.macro)
    return (actual - cons) / max(abs(cons), 0.01)


def _findings_co(c: Company) -> bool:
    return bool(data.SECTORS[c.sector].get("weekly_findings"))


def report_earnings(state: GameState, c: Company, rng: random.Random) -> None:
    macro = state.macro
    open_book = _findings_co(c)    # announces everything weekly: no games, no guidance, no surprises
    consensus = consensus_annual(state, c) / 4.0 * (1.0 + rng.gauss(0, 0.004))
    actual = reported_eps_annual(c, macro) / 4.0 * math.exp(rng.gauss(0, 0.008))

    # A dishonest management may "find" earnings to avoid a miss (hidden until exposed)
    if not open_book and actual < consensus and c.management.honesty < 0.4 and actual > 0 and rng.random() < 0.6:
        needed = consensus / actual - 1.0 + 0.004
        if needed < 0.05:
            c.accounting_inflation += needed
            actual *= 1.0 + needed

    surprise = (actual - consensus) / max(abs(consensus), 0.01)

    # Guidance: management's (biased) read of its own growth
    style = c.management.style
    bias = {"visionary": 0.02, "cautious": -0.015}.get(style, 0.0) + (0.01 if c.management.honesty < 0.4 else 0.0)
    real_growth = true_growth(state, c) - cyclical_growth(c, macro.gdp_growth)
    guidance = real_growth + bias + rng.gauss(0, 0.02 * (1.2 - c.management.competence))
    if guidance < -0.02 and c.management.honesty < 0.5 and rng.random() < 0.5:
        guidance = None
    if open_book:
        guidance = None

    interest = c.debt * interest_rate_on_debt(macro) / c.shares
    new_core = (actual * 4.0 + interest) / max(0.05, _operating_mult(c, state))

    def learn():
        if open_book:
            c.perceived_core_eps = max(0.05, new_core)
            c.core_eps = c.perceived_core_eps
            return
        history = c.reported_cores
        if len(history) >= 4:
            implied = math.log(max(new_core, 0.01) / max(history[-4], 0.01))
        elif history:
            implied = math.log(max(new_core, 0.01) / max(history[-1], 0.01)) * 4.0
        else:
            implied = c.perceived_growth
        implied = clamp(implied, -0.3, 0.4)
        # Strip out the part explained by the economy (valuation adds that separately)
        implied -= cyclical_growth(c, macro.reported_gdp) * 0.5
        if guidance is None:
            pg = 0.8 * c.perceived_growth + 0.2 * implied - 0.01
        else:
            pg = 0.75 * c.perceived_growth + 0.1 * implied + 0.15 * guidance
        pg = clamp(pg, c.perceived_growth - 0.02, c.perceived_growth + 0.02)
        c.perceived_growth = clamp(pg, -0.08, 0.20)
        c.perceived_core_eps = max(0.05, new_core)
        if c.segment:            # results show the split between the two businesses
            split_text.append(segments.on_earnings(c))

    split_text = []
    reprice(c, macro, learn, immediate=0.65)
    kick(c, state, clamp(0.3 * surprise, -0.04, 0.04))   # headline reaction on top
    c.reported_cores.append(new_core)
    c.reported_cores = c.reported_cores[-8:]

    # Dividend decided a few weeks ago (see plan_dividend)
    dividend_msg = ""
    plan = next((p for p in state.planned if p.ticker == c.ticker and p.kind == "dividend"), None)
    if plan:
        old = c.dividend_q
        c.dividend_q = plan.params["new"]
        state.planned.remove(plan)
        resolve_fact(state, plan.fact, plan.fact_direction)
        if old > 0 and c.dividend_q < old:
            dividend_msg = "; CUTS dividend %.0f%%" % ((1 - c.dividend_q / old) * 100)
            kick(c, state, -0.04)
        elif c.dividend_q > old:
            dividend_msg = "; raises dividend %.0f%%" % ((c.dividend_q / old - 1) * 100) if old > 0 else "; starts paying a dividend"
            kick(c, state, 0.01)

    quarter = "%s Y%d" % (QUARTERS[c.quarter_index % 4], c.quarter_index // 4 + 1)
    guide_text = "withholds guidance" if guidance is None else "guides %.0f%% growth" % (guidance * 100)
    if open_book:
        guide_text = "no guidance: results are whatever the expeditions find"
    beat = "beats" if surprise > 0.005 else ("misses" if surprise < -0.005 else "matches")
    headline = "%s %s: EPS $%.2f vs $%.2f expected (%s, %+.1f%%); %s%s%s" % (
        c.name, quarter, actual, consensus, beat, surprise * 100, guide_text, "".join(split_text), dividend_msg)
    post(state, "earnings", c.ticker, headline, "Earnings report", 1 if surprise > 0 else -1)
    from .models import EarningsReport
    c.earnings.append(EarningsReport(week=state.week, quarter=quarter, eps=actual, consensus=consensus,
                                     surprise=surprise, guidance=guidance, guidance_text=guide_text,
                                     dividend=c.dividend_q))
    c.earnings = c.earnings[-12:]
    resolve_fact(state, earnings_fact(c), 1 if surprise > 0 else -1)
    c.quarter_index += 1
    c.next_earnings_week += 13
    plan_quarterly_actions(state, c, rng)


def pay_dividend(state: GameState, c: Company) -> float:
    """Pay the quarterly dividend out of company cash. Returns dividend per share."""
    if c.dividend_q <= 0:
        return 0.0
    pay(c, c.dividend_q * c.shares)
    return c.dividend_q


def plan_dividend(state: GameState, c: Company, rng: random.Random) -> None:
    """Three weeks before results, the board decides the dividend (can leak)."""
    eps_annual = reported_eps_annual(c, state.macro)
    target = max(0.0, c.payout * eps_annual / 4.0)
    old = c.dividend_q
    operating = max(1.0, c.core_eps * macro_multiplier(c, state.macro) * c.shares)
    stressed = c.debt / operating > 4.0 or eps_annual <= 0
    new = old
    if stressed or (old > 0 and target < old * 0.6):
        new = round(target * (0.5 if stressed else 1.0), 2)
    elif target > old * 1.08 and c.management.style != "cautious":
        new = round(old + 0.5 * (target - old), 2) if old > 0 else round(target * 0.5, 2)
    if abs(new - old) < 0.005:
        return
    direction = 1 if new > old else -1
    p = PlannedAction(id=state.new_id(), ticker=c.ticker, kind="dividend", week=c.next_earnings_week, params={"new": new})
    p.fact = "dividend:%d" % p.id
    p.fact_direction = direction
    state.planned.append(p)


def rebase_history(c: Company, ratio: float) -> None:
    """Share count or acquired earnings changed: restate past per-share figures so
    the market does not mistake it for organic growth."""
    c.reported_cores = [x * ratio for x in c.reported_cores]


# ---------------------------------------------------------------------------
# Management decisions
# ---------------------------------------------------------------------------
def plan_action(state: GameState, c: Company, kind: str, week: int, rng: random.Random, forced: bool = False,
                **params) -> PlannedAction:
    direction = {"buyback": 1, "cost_cut": 1, "expansion": 1, "acquisition": -1, "equity_raise": -1,
                 "ceo_exit": -1}[kind]
    p = PlannedAction(id=state.new_id(), ticker=c.ticker, kind=kind, week=week, params=dict(params, forced=forced))
    p.fact = "%s:%d" % (kind, p.id)
    p.fact_direction = direction
    if kind == "expansion":
        p.params["thing"] = rng.choice(c.products)
    state.planned.append(p)
    return p


def plan_quarterly_actions(state: GameState, c: Company, rng: random.Random) -> None:
    if _findings_co(c):
        return      # company policy: its only news is the weekly findings bulletin
    if any(p.ticker == c.ticker and p.kind != "dividend" for p in state.planned):
        return
    style = c.management.style
    cap = market_cap(c)
    excess = c.cash - 0.05 * cap
    operating = max(1.0, c.core_eps * macro_multiplier(c, state.macro) * c.shares)
    coverage = operating / max(1.0, c.debt * interest_rate_on_debt(state.macro))
    cheapness = true_value(state, c) / c.price     # management knows the truth
    when = state.week + rng.randint(2, 6)

    if coverage < 2.0 or (c.cash <= 0 and coverage < 3.0):
        plan_action(state, c, "equity_raise", when, rng)
        return

    history = c.price_history[-26:]
    if len(history) >= 26 and history[-1] / history[0] < 0.7 and rng.random() < 0.35 \
            and state.week - c.management.since_week > 26:
        plan_action(state, c, "ceo_exit", when, rng)
        return

    acquire_chance = {"empire_builder": 0.35, "disciplined": 0.05, "visionary": 0.08}.get(style, 0.04)
    if rng.random() < acquire_chance and coverage > 5.0:
        plan_action(state, c, "acquisition", when, rng)
        return

    buyback = False
    if excess > 0:
        if style == "disciplined" and cheapness > 1.08:
            buyback = True
        elif style == "shareholder_friendly":
            buyback = True
        elif style == "cautious" and cheapness > 1.25:
            buyback = True
        elif rng.random() < 0.1:
            buyback = True
    if buyback:
        plan_action(state, c, "buyback", when, rng, amount=min(excess, 0.03 * cap))
        return

    if style == "visionary" and rng.random() < 0.4 or rng.random() < 0.05:
        plan_action(state, c, "expansion", when, rng)
        return

    real_growth = true_growth(state, c) - cyclical_growth(c, state.macro.gdp_growth)
    if real_growth < 0.01 and style != "visionary" and rng.random() < 0.35:
        plan_action(state, c, "cost_cut", when, rng)


def execute_planned(state: GameState, rng: random.Random) -> None:
    for p in list(state.planned):
        if p.kind == "dividend" or state.week < p.week:
            continue
        state.planned.remove(p)
        c = state.companies[p.ticker]
        EXECUTORS[p.kind](state, c, p, rng)
        resolve_fact(state, p.fact, p.fact_direction)


def _buyback(state: GameState, c: Company, p: PlannedAction, rng: random.Random) -> None:
    amount = min(max(p.params.get("amount", 0.0), 0.0), max(c.cash, 0.0)) if not p.params.get("forced") \
        else 0.04 * market_cap(c)
    if amount <= 0:
        amount = 0.02 * market_cap(c)
    retired = amount / c.price
    ratio = c.shares / (c.shares - retired)

    def buy():
        pay(c, amount)
        c.shares -= retired
        c.core_eps *= ratio
        c.perceived_core_eps *= ratio
        rebase_history(c, ratio)
    reprice(c, state.macro, buy, immediate=1.0)
    kick(c, state, 0.015)
    post(state, "corporate", c.ticker, "%s announces %s share buyback (%.1f%% of its shares)"
         % (c.name, money(amount), retired / (c.shares + retired) * 100), "Company news", 1)


def _acquisition(state: GameState, c: Company, p: PlannedAction, rng: random.Random) -> None:
    empire = c.management.style == "empire_builder"
    size = market_cap(c) * rng.uniform(0.05, 0.15)
    target = "%s %s" % (rng.choice(TARGET_ADJECTIVES), rng.choice(TARGET_NOUNS.get(c.sector, ["Holdings"])))
    eps_now = max(0.05, c.core_eps * macro_multiplier(c, state.macro))
    paid_multiple = (c.price / eps_now) * rng.uniform(1.15, 1.5 if empire else 1.3)
    added = size / paid_multiple / c.shares / macro_multiplier(c, state.macro)
    quality = rng.gauss((c.management.competence - 0.5) * 1.5 - (0.4 if empire else 0.0), 1.0)

    def deal():
        pay(c, size)
        rebase_history(c, (c.perceived_core_eps + added) / c.perceived_core_eps)
        c.core_eps += added
        c.perceived_core_eps += added
    reprice(c, state.macro, deal, immediate=1.0)
    kick(c, state, -0.025 if empire else -0.008)
    post(state, "corporate", c.ticker, "%s agrees to buy %s for %s, paying %.0fx earnings"
         % (c.name, target, money(size), paid_multiple), "Company news", -1)
    start_integration(state, c, rng, target, quality)


def _equity_raise(state: GameState, c: Company, p: PlannedAction, rng: random.Random) -> None:
    raised = market_cap(c) * rng.uniform(0.05, 0.10)
    new_shares = raised / (c.price * 0.95)
    ratio = c.shares / (c.shares + new_shares)

    def sell():
        c.cash += raised
        c.shares += new_shares
        c.core_eps *= ratio
        c.perceived_core_eps *= ratio
        rebase_history(c, ratio)
    reprice(c, state.macro, sell, immediate=1.0)
    kick(c, state, -0.03)
    post(state, "corporate", c.ticker, "%s sells %s of new shares at a discount to shore up its balance sheet"
         % (c.name, money(raised)), "Company news", -1)


def _cost_cut(state: GameState, c: Company, p: PlannedAction, rng: random.Random) -> None:
    jobs = rng.choice([4, 6, 8, 10, 12])

    def cut():
        c.core_eps *= 1.03
        c.perceived_core_eps *= 1.02
        c.base_growth -= 0.003
    reprice(c, state.macro, cut, immediate=0.8)
    kick(c, state, 0.01)
    post(state, "corporate", c.ticker, "%s to cut %d%% of jobs in cost overhaul" % (c.name, jobs), "Company news", 1)


def _expansion(state: GameState, c: Company, p: PlannedAction, rng: random.Random) -> None:
    cost = market_cap(c) * 0.02
    thing = p.params.get("thing") or rng.choice(c.products)

    def invest():
        pay(c, cost)
        c.growth_boost += 0.03 * (c.management.competence - 0.3)
        c.perceived_growth += 0.008
    reprice(c, state.macro, invest, immediate=1.0)
    post(state, "corporate", c.ticker, "%s commits %s to expand %s" % (c.name, money(cost), thing), "Company news", 1)
    if c.sector != "Pharmaceuticals" and c.sector != "Energy" and not any(
            s.active and s.ticker == c.ticker and s.kind == "product_launch" for s in state.storylines):
        start_product_launch(state, c, rng)


def _ceo_exit(state: GameState, c: Company, p: PlannedAction, rng: random.Random) -> None:
    if not any(s.active and s.ticker == c.ticker and s.kind == "ceo_departure" for s in state.storylines):
        start_ceo_departure(state, c, rng, "ousted")


EXECUTORS = {"buyback": _buyback, "acquisition": _acquisition, "equity_raise": _equity_raise,
             "cost_cut": _cost_cut, "expansion": _expansion, "ceo_exit": _ceo_exit}


# ---------------------------------------------------------------------------
# Insider trading (public filings)
# ---------------------------------------------------------------------------
def insider_activity(state: GameState, rng: random.Random) -> None:
    for c in state.companies.values():
        if rng.random() > 0.10:
            continue
        if _findings_co(c):
            ratio = 1.0         # insiders know nothing the bulletin has not told everyone
        else:
            ratio = true_value(state, c) / c.price
        if c.accounting_inflation > 0.02:
            ratio *= 0.85      # they know the books are dressed up
        who = rng.choice(["CEO " + c.management.ceo, "CFO", "a director", "the head of sales"])
        if ratio > 1.12 and rng.random() < 0.6:
            trade = InsiderTrade(state.week, c.ticker, who, "buy", rng.uniform(0.2, 3.0) * 1e6, False)
        elif ratio < 0.9 and rng.random() < 0.6:
            trade = InsiderTrade(state.week, c.ticker, who, "sell", rng.uniform(2.0, 25.0) * 1e6, False)
        elif rng.random() < 0.5:
            trade = InsiderTrade(state.week, c.ticker, who, "sell", rng.uniform(1.0, 10.0) * 1e6, True)
        else:
            continue
        state.insider_trades.append(trade)
        kind = "pre-planned sale" if trade.planned else trade.action
        post(state, "insider", c.ticker, "Filing: %s of %s %s %s of stock" % (
            trade.who, c.name, {"buy": "bought", "sell": "sold"}[trade.action], money(trade.value))
             + (" (pre-planned sale)" if trade.planned else ""), "Regulatory filing",
             1 if trade.action == "buy" else (0 if trade.planned else -1))
        if not trade.planned:
            kick(c, state, 0.004 if trade.action == "buy" else -0.002)
