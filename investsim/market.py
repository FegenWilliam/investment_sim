"""How prices are formed.

price = fair value the market believes in  x  exp(sentiment)

* The market's fair value comes from PUBLIC beliefs: the earnings it has seen
  reported (``perceived_core_eps``), the growth it expects (``perceived_growth``),
  the economy as published, oil, interest rates and the balance sheet.
* The truth (``core_eps``, ``base_growth``...) evolves in secret. It reaches the
  market through earnings reports, news, rumors, analysts and insiders.
* ``sentiment`` is mood/noise: market-wide swings, sector swings, company noise,
  reactions to rumors and trades. It slowly fades back to zero, so mispricings
  close over time.
"""
import math
import random
from typing import Callable, Dict

from . import data
from .models import Company, GameState, Macro

# Sentiment fades by this fraction every week (half-life ~11 weeks).
SENTIMENT_DECAY = 0.06
EQUITY_RISK_PREMIUM = 0.05      # normal level; macro.risk_premium moves around it
RETURN_ON_EQUITY = 0.20      # used to turn growth into required reinvestment
NORMAL_OIL = 80.0

REGIMES = {
    #               GDP target, inflation target, weekly market shock, oil anchor
    "expansion": {"gdp": 0.030, "infl": 0.028, "shock": 0.009, "oil": 82.0},
    "slowdown": {"gdp": 0.010, "infl": 0.032, "shock": 0.012, "oil": 78.0},
    "recession": {"gdp": -0.025, "infl": 0.017, "shock": 0.016, "oil": 62.0},
    "recovery": {"gdp": 0.025, "infl": 0.020, "shock": 0.013, "oil": 75.0},
}
REGIME_EXIT = {  # weekly chance of moving to the next regime
    "expansion": [("slowdown", 1 / 45)],
    "slowdown": [("recession", 1 / 18), ("expansion", 1 / 25)],
    "recession": [("recovery", 1 / 14)],
    "recovery": [("expansion", 1 / 12)],
}
CYCLE_SENSITIVITY = 2.0   # how much a 1% GDP miss moves a beta-1 company's growth


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


# ---------------------------------------------------------------------------
# Valuation
# ---------------------------------------------------------------------------
def macro_multiplier(c: Company, macro: Macro, oil: float = 0.0) -> float:
    """Earnings boost/drag from oil and interest rates (both public)."""
    oil_effect = ((oil or macro.oil) / NORMAL_OIL) ** c.oil_beta
    rate_effect = 1.0 + c.rate_beta * (macro.policy_rate - 3.0)
    return oil_effect * max(0.3, rate_effect)


OIL_PERSISTENCE = 0.4    # share of today's oil price investors expect to last


def valuation_oil(macro: Macro) -> float:
    """Oil prices drift back to normal, so a stock is valued on a blend of today's
    price and the normal one: a 20% oil spike is worth far less than 20% more
    oil profits forever."""
    return math.exp(OIL_PERSISTENCE * math.log(macro.oil) + (1 - OIL_PERSISTENCE) * math.log(NORMAL_OIL))


def discount_rate(c: Company, macro: Macro) -> float:
    ev = max(1.0, c.price * c.shares + c.debt)
    leverage_risk = 0.02 * c.debt / ev
    # Stocks are long-lived, so they discount at a long-term rate that only
    # partly follows the central bank's short-term rate. Markets look ahead: they
    # price the rate expected after the next meeting, so a decision that was
    # expected moves nothing and the news is in what changes the expectation.
    long_rate = 0.03 + 0.35 * (macro.cb_expectation - 3.0) / 100.0
    return long_rate + macro.risk_premium + c.risk + leverage_risk


def cyclical_growth(c: Company, gdp: float) -> float:
    return c.econ_beta * (gdp - 0.02) * CYCLE_SENSITIVITY


def true_growth(state: GameState, c: Company) -> float:
    """HIDDEN: the growth rate the business is really achieving right now."""
    m = state.macro
    return (c.base_growth + c.growth_boost + cyclical_growth(c, m.gdp_growth)
            + m.sector_demand.get(c.sector, 0.0) + (c.management.competence - 0.5) * 0.03)


def interest_rate_on_debt(macro: Macro) -> float:
    return macro.policy_rate / 100.0 + 0.015


def _value(c: Company, macro: Macro, eps: float, growth: float, gdp: float) -> float:
    eps *= macro_multiplier(c, macro, valuation_oil(macro))
    g_short = clamp(growth + cyclical_growth(c, gdp), -0.6, 0.6)
    r = discount_rate(c, macro)
    g_long = clamp(0.35 * growth + 0.015, -0.02, r - 0.035)
    pe = (1.0 - max(0.0, g_long) / RETURN_ON_EQUITY) / (r - g_long)
    per_share = eps * (1.0 + g_short) * pe
    if c.disruption_weeks > 0:    # temporary lost profits (strikes, shortages) are public
        per_share -= eps * c.disruption_hit * c.disruption_weeks / 52.0
    per_share += (c.cash - c.debt) / c.shares
    return max(0.5, per_share)


def fair_value(c: Company, macro: Macro) -> float:
    """What the market thinks a share is worth, from public information only."""
    return _value(c, macro, c.perceived_core_eps, c.perceived_growth, macro.reported_gdp)


def true_value(state: GameState, c: Company) -> float:
    """HIDDEN: what a share is really worth (used by insiders and analysts)."""
    if data.SECTORS[c.sector].get("weekly_findings"):
        return fair_value(c, state.macro)     # it hides nothing
    g = c.base_growth + c.growth_boost + (c.management.competence - 0.5) * 0.03 \
        + state.macro.sector_demand.get(c.sector, 0.0)
    eps = c.core_eps
    if c.segment:          # a household craze or scare that will fade is not worth much
        from .segments import lasting_core_eps
        eps = lasting_core_eps(c)
    return _value(c, state.macro, eps, g, state.macro.gdp_growth)


def reported_eps_annual(c: Company, macro: Macro) -> float:
    """Annualised EPS as it would be reported right now (true earnings + any accounting games)."""
    operating = c.core_eps * macro_multiplier(c, macro) * (1.0 - (c.disruption_hit if c.disruption_weeks > 0 else 0.0))
    interest = c.debt * interest_rate_on_debt(macro) / c.shares
    return (operating - interest) * (1.0 + c.accounting_inflation)


def update_price(c: Company, macro: Macro) -> None:
    c.price = max(0.5, fair_value(c, macro) * math.exp(c.sentiment))


def reprice(c: Company, macro: Macro, change: Callable[[], None], immediate: float = 0.7) -> float:
    """Apply a change to the market's beliefs, letting only part of it hit the price now.

    ``immediate`` = share of the new information priced in at once. The rest is
    parked in sentiment as a gap that closes over the next weeks (the market
    under-reacts, so news keeps "drifting"). Above 1 means an over-reaction that
    later reverses. Returns the log change in fair value.
    """
    before = fair_value(c, macro)
    change()
    after = fair_value(c, macro)
    move = math.log(after / before)
    c.sentiment -= (1.0 - immediate) * move
    c.sentiment = clamp(c.sentiment, -1.2, 1.2)
    update_price(c, macro)
    return move


# ---------------------------------------------------------------------------
# Weekly dynamics
# ---------------------------------------------------------------------------
def step_macro(state: GameState, rng: random.Random) -> None:
    m = state.macro
    m.regime_weeks += 1
    for nxt, p in REGIME_EXIT[m.regime]:
        if rng.random() < p:
            m.regime = nxt
            m.regime_weeks = 0
            break
    reg = REGIMES[m.regime]
    m.gdp_growth += 0.07 * (reg["gdp"] - m.gdp_growth) + rng.gauss(0, 0.0012)
    oil_infl = 0.012 * math.log(m.oil / NORMAL_OIL)
    m.inflation += 0.05 * (reg["infl"] + oil_infl - m.inflation) + rng.gauss(0, 0.0008)
    m.inflation = clamp(m.inflation, -0.01, 0.12)

    x = math.log(m.oil)
    x += 0.03 * (math.log(reg["oil"]) - x) + rng.gauss(0, 0.025)
    m.oil = clamp(math.exp(x), 25.0, 220.0)

    for sector in m.sector_demand:
        m.sector_demand[sector] = 0.96 * m.sector_demand[sector] + rng.gauss(0, 0.006)

    m.oil_history.append(m.oil)


def market_shock(state: GameState, rng: random.Random) -> float:
    sigma = REGIMES[state.macro.regime]["shock"]
    shock = rng.gauss(0, sigma)
    if rng.random() < 0.02:          # the occasional violent week
        shock *= 3.0
    return shock


def step_company(state: GameState, c: Company, m_shock: float, s_shock: float, rng: random.Random) -> None:
    m = state.macro
    # Truth evolves in secret
    g = true_growth(state, c)
    c.core_eps *= math.exp(g / 52.0 + rng.gauss(0, c.eps_vol))
    c.core_eps = max(0.05, c.core_eps)
    c.growth_boost = clamp(c.growth_boost * 0.985, -0.08, 0.08)

    # The market extrapolates the growth it believes in
    pg = c.perceived_growth + cyclical_growth(c, m.reported_gdp)
    c.perceived_core_eps *= math.exp(clamp(pg, -0.6, 0.6) / 52.0)

    # Cash flow: profits minus what is reinvested to grow
    disrupted = c.disruption_hit if c.disruption_weeks > 0 else 0.0
    operating = c.core_eps * macro_multiplier(c, m) * (1.0 - disrupted) * c.shares
    interest = c.debt * interest_rate_on_debt(m)
    c.cash += (operating - interest) * (1.0 - c.reinvest) / 52.0
    if c.cash < 0:
        c.debt -= c.cash
        c.cash = 0.0
    if c.disruption_weeks > 0:
        c.disruption_weeks -= 1

    # Mood: market, sector and company noise, fading back to zero
    c.sentiment = (c.sentiment * (1.0 - SENTIMENT_DECAY) + c.market_beta * m_shock + s_shock
                   + rng.gauss(0, c.idio_vol))
    c.sentiment = clamp(c.sentiment, -1.2, 1.2)


def borrow_fee_for(short_interest: float) -> float:
    """Annual fee to borrow shares: cheap while few are short, then it climbs as
    lenders run out of shares (0.5% at 2-3% short, ~5% at 12%, ~10% at 22%)."""
    return clamp(0.004 + 0.5 * max(0.0, short_interest - 0.025), 0.004, 0.30)


def update_index(state: GameState, old_prices: Dict[str, float], dividends: Dict[str, float]) -> None:
    """Cap-weighted total-return index of all companies."""
    total_cap = sum(old_prices[t] * c.shares for t, c in state.companies.items())
    ret = 0.0
    for t, c in state.companies.items():
        w = old_prices[t] * c.shares / total_cap
        ret += w * ((c.price + dividends.get(t, 0.0)) / old_prices[t] - 1.0)
    state.index_level *= 1.0 + ret
    state.index_history.append(state.index_level)
