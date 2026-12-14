"""AI hedge funds. They play by the same rules as you and see only public
information (``PublicView``): prices, reported earnings, news, rumors with the
outlets' track records, analyst calls, insider filings and economic data.

Each fund turns its view into target portfolio weights, then trades towards
them. Weights are fractions of the fund's equity (negative = short).

* Granite Value Partners  - value: buys stocks trading below its own earnings-based
  valuation, leans on insider buying, buybacks and the best analysts.
* Velocity Capital        - momentum: rides trends and post-earnings drift, with stop-losses.
* Catalyst Event Fund     - event-driven: trades earnings surprises, over-reactions,
  insider buys and credible rumors ahead of scheduled outcomes.
* Atlas Macro             - macro: reads growth, inflation, rates and oil to rotate between
  cyclical and defensive sectors, the index fund and T-bills.
"""
import math
from typing import Dict, List

from . import accounts
from .models import Account, GameState
from .public import PublicView

MAX_POSITION = 0.25
TRADE_THRESHOLD = 0.03      # ignore tiny rebalances (they cost spread)
NORMAL_WEEKLY_VOL = 0.055   # above this a stock's position limit shrinks with the square of its volatility
LOTTERY_LIMIT = 0.05        # most any fund puts in a findings (lottery) stock


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def cycle_score(info: Dict) -> float:
    """How cyclical a company is (1 defensive .. 5 very cyclical). A split company
    (BLUE) mixes a cyclical bulk side (4) and a defensive household side (1) by its
    last reported split, so the funds see it get calmer as household grows."""
    if info.get("household_share") is not None:
        return 4.0 - 3.0 * info["household_share"]
    return info["cycle_score"]


def logit(p: float) -> float:
    p = clamp(p, 0.02, 0.98)
    return math.log(p / (1 - p))


# ---------------------------------------------------------------------------
# Shared research tools (public information only)
# ---------------------------------------------------------------------------
def own_growth_estimate(v: PublicView, t: str) -> float:
    guidance = v.last_guidance(t)
    yoy = v.eps_growth(t)
    parts = []
    if guidance is not None:
        parts.append(guidance)
    if yoy is not None:
        parts.append(clamp(yoy, -0.15, 0.25))
    if not parts:
        return 0.04
    return clamp(sum(parts) / len(parts), -0.08, 0.18)


def own_value(v: PublicView, t: str) -> float:
    """A simple discounted-earnings valuation built from reported numbers."""
    eps = v.eps_ttm(t)
    if eps is None or eps <= 0:
        return v.price(t)
    info = v.company(t)
    m = v.macro()
    g = own_growth_estimate(v, t)
    r = 0.03 + 0.35 * (m["policy_rate"] - 3.0) / 100 + 0.05 + 0.004 * cycle_score(info)
    g_long = clamp(0.35 * g + 0.015, -0.02, r - 0.035)
    pe = (1 - max(0.0, g_long) / 0.2) / (r - g_long)
    cyc = (cycle_score(info) - 2.5) * 0.35 * (m["gdp"] - 0.02) * 2
    value = eps * (1 + g + cyc) * pe + (info["cash"] - info["debt"]) / info["shares"]
    return max(0.5, value)


def lottery(v: PublicView, t: str) -> bool:
    """A stock driven by its public weekly findings bulletin: earnings, trends and
    valuations say nothing about the next draw (public: the sector blurb says so)."""
    return bool(v.company(t)["weekly_findings"])


def position_limit(v: PublicView, t: str) -> float:
    """Risk control every fund uses: the wilder a stock, the smaller the most it will hold."""
    vol = v.volatility(t, 52)
    limit = MAX_POSITION * min(1.0, (NORMAL_WEEKLY_VOL / max(vol, 1e-6)) ** 2)
    return min(limit, LOTTERY_LIMIT) if lottery(v, t) else limit


def insider_score(v: PublicView, t: str, weeks: int = 13) -> float:
    s = 0.0
    for x in v.insider_trades(t, weeks):
        if x.planned:
            continue
        s += 1.0 if x.action == "buy" else -0.5
    return s


def rumor_score(v: PublicView, t: str, max_age: int = 10) -> float:
    """Net evidence from open rumors, weighting each outlet by its track record."""
    s = 0.0
    for r in v.rumors(t):
        if v.week - r["week"] > max_age:
            continue
        s += r["direction"] * max(0.0, logit(r["precision"]))
    return s


BULL_WORDS = ("buy", "buying", "long", "bull", "bullish", "cheap", "undervalued", "beat", "beats", "rally",
              "upside", "adding", "strong", "love", "moon", "bargain", "accumulate", "loading")
BEAR_WORDS = ("sell", "selling", "short", "shorting", "bear", "bearish", "expensive", "overvalued", "miss",
              "crash", "dump", "avoid", "weak", "fraud", "trouble", "doomed", "bubble", "downside", "exit")


def chatter_views(v: PublicView, a: Account, since_week: int) -> Dict[str, List]:
    """What other players' notes seem to say about each ticker: ticker -> [score, who].
    A note counts for more when its writer has been beating the index."""
    names = {t: v.company(t)["name"].lower() for t in v.tickers}
    idx = v.market_return()
    out = {}
    for week, who, text, _ in v.chatter(since_week):
        if who == a.name:
            continue
        words = [w.strip(".,!?;:()'\"").lower() for w in text.split()]
        tone = sum(w in BULL_WORDS for w in words) - sum(w in BEAR_WORDS for w in words)
        if tone == 0:
            continue
        lower = text.lower()
        mentioned = [t for t in v.tickers if t.lower() in words or names[t] in lower]
        trust = clamp(1.0 + 4.0 * (v.player_return(who) - idx), 0.3, 2.0)
        for t in mentioned:
            cur = out.setdefault(t, [0.0, who])
            cur[0] += clamp(tone, -2, 2) * trust
    return out


def best_analyst_view(v: PublicView, t: str) -> float:
    """Price-target upside weighted by each firm's track record (above coin-flip only)."""
    num = den = 0.0
    for firm, (rating, target, week) in v.ratings(t).items():
        _, _, prec = v.analyst_record(firm)
        w = max(0.0, prec - 0.5)
        num += w * (target / v.price(t) - 1.0)
        den += w
    return num / den if den else 0.0


def recent_buyback(v: PublicView, t: str, weeks: int = 13) -> bool:
    return any("buyback" in n.headline for n in v.news(weeks, t, ["corporate"]))


# ---------------------------------------------------------------------------
# Strategies -> target weights (+ index fund weight) and reasons
# ---------------------------------------------------------------------------
def value_targets(v: PublicView, a: Account):
    scores = {}
    for t in v.tickers:
        if lottery(v, t):
            continue        # no earnings-based edge in a stock that re-rolls every week
        val = own_value(v, t)
        s = 0.5 * math.log(val / v.price(t)) + 0.5 * best_analyst_view(v, t)
        s += 0.02 * clamp(insider_score(v, t), -2, 3)
        if recent_buyback(v, t) and v.company(t)["style"] == "disciplined":
            s += 0.03
        scores[t] = s
    picks = sorted((t for t in scores if scores[t] > 0.06), key=lambda t: -scores[t])[:5]
    weights = {}
    total = sum(scores[t] for t in picks)
    for t in picks:
        weights[t] = min(MAX_POSITION, 1.1 * scores[t] / total) if total else 0
    worst = min(scores, key=scores.get)
    if scores[worst] < -0.25:
        weights[worst] = -0.10
    reasons = {t: "value: %+.0f%% upside to its estimate" % (scores[t] * 100) for t in weights}
    index_w = max(0.0, 0.6 - sum(max(0, w) for w in weights.values()))
    return weights, index_w, reasons


def momentum_targets(v: PublicView, a: Account):
    """Earnings momentum: companies that keep beating tend to keep beating, because
    the market only slowly raises its growth expectations."""
    mem = a.memory.setdefault("stops", {})
    scores = {}
    for t in v.tickers:
        if lottery(v, t):
            continue        # its trends are luck, not momentum
        surprises = sum(e.surprise for e in v.earnings(t)[-3:])
        upgrades = sum(n.tone for n in v.news(8, t, ["analyst"]))
        trend = v.ret(t, 26, skip=1) - v.index_ret(26, skip=1)
        scores[t] = 2.0 * surprises + 0.02 * upgrades + 0.3 * trend
    ranked = sorted(scores, key=lambda t: -scores[t])
    weights = {}
    for t in ranked[:3]:
        if scores[t] > 0.03 and mem.get(t, 0) <= v.week:
            weights[t] = 0.28
    for t in ranked[-2:]:
        if scores[t] < -0.03 and mem.get(t, 0) <= v.week:
            weights[t] = -0.15
    # stop-losses: exit positions that went 12% against us and sit out for 4 weeks
    for t in list(a.longs):
        if v.price(t) < a.cost_basis.get(t, v.price(t)) * 0.88:
            weights.pop(t, None)
            mem[t] = v.week + 4
    for t in list(a.shorts):
        if v.price(t) > a.short_basis.get(t, v.price(t)) * 1.12:
            weights.pop(t, None)
            mem[t] = v.week + 4
    reasons = {t: "earnings momentum: last 3 surprises %+.0f%%, 26-week trend %+.0f%% vs market" % (
        sum(e.surprise for e in v.earnings(t)[-3:]) * 100, (v.ret(t, 26, 1) - v.index_ret(26, 1)) * 100) for t in weights}
    return weights, 0.35, reasons


OVERREACTION_WORDS = ("recalls", "discloses hack", "go on strike", "short report", "halts", "idle", "shortage",
                      "Port congestion")


def event_targets(v: PublicView, a: Account):
    book = a.memory.setdefault("events", {})    # ticker -> [weight, expiry week, reason]
    week = v.week

    def add(t, w, weeks, why):
        cur = book.get(t)
        if cur and abs(cur[0]) >= abs(w) and cur[1] >= week + weeks:
            return
        book[t] = [w, week + weeks, why]

    for t in v.tickers:
        surprise, ago = v.last_surprise(t)
        if surprise is not None and ago == 0:
            if surprise > 0.03:
                add(t, 0.12, 8, "post-earnings drift after %+.0f%% beat" % (surprise * 100))
            elif surprise < -0.03:
                add(t, -0.10, 8, "post-earnings drift after %+.0f%% miss" % (surprise * 100))
        for n in v.news(1, t, ["event"]):
            if any(w in n.headline for w in OVERREACTION_WORDS):
                if "short report" in n.headline and insider_score(v, t, 26) < 0:
                    add(t, -0.10, 8, "short report + insider selling")
                else:
                    add(t, 0.08, 6, "buying the over-reaction: " + n.headline[:50])
        if insider_score(v, t, 4) >= 1:
            add(t, 0.10, 10, "insiders buying")
        rs = rumor_score(v, t)
        if abs(rs) >= 0.5:
            add(t, clamp(0.08 * rs, -0.2, 0.2), 5, "credible rumors (score %+.1f)" % rs)
    # Table talk: the fund half-trusts other players, more so the ones who are winning
    for t, (score, who) in chatter_views(v, a, week - 1).items():
        if abs(score) >= 1.0:
            add(t, clamp(0.03 * score, -0.08, 0.08), 3, "%s is talking it %s" % (who, "up" if score > 0 else "down"))

    weights = {}
    reasons = {}
    for t in list(book):
        w, expiry, why = book[t]
        if expiry < week:
            del book[t]
            continue
        weights[t] = clamp(w, -MAX_POSITION, MAX_POSITION)
        reasons[t] = "event: " + why
    index_w = max(0.3, 0.8 - sum(abs(w) for w in weights.values()) * 0.5)
    return weights, index_w, reasons


def macro_targets(v: PublicView, a: Account):
    """Reads the business survey (it leads GDP), rates and oil. Stocks rally once
    surveys turn up and lag once they fade, so the fund adds market exposure (on
    margin) while the survey improves and cuts it when the survey weakens."""
    m = v.macro()
    hist = [x for _, x in m["pmi_history"]] or [50.0]
    pmi = hist[-1]
    change = hist[-1] - hist[-3] if len(hist) >= 3 else 0.0
    level = "high" if pmi > 52 else ("low" if pmi < 48 else "middling")
    rising = change > 0
    # The market prices a survey turn only gradually, so the fund leans into the
    # direction of the survey and keeps sector bets small.
    index_w, tilt = {
        ("low", True): (1.6, 0.4), ("middling", True): (1.5, 0.3), ("high", True): (1.3, 0.1),
        ("low", False): (0.8, 0.0), ("middling", False): (0.6, -0.2), ("high", False): (1.0, -0.2),
    }[(level, rising)]
    phase = "%s and %s" % (level, "improving" if rising else "fading")
    hikes = m["cb_expectation"] - m["policy_rate"]
    oil = m["oil_history"]
    oil_trend = (oil[-1] / oil[-9] - 1) if len(oil) >= 9 else 0.0

    weights = {}
    reasons = {}
    for t in v.tickers:
        info = v.company(t)
        cyc = (cycle_score(info) - 3) / 2.0          # -1 defensive .. +1 cyclical
        w = 0.12 * tilt * cyc
        if info["sector"] == "Energy":
            w += clamp(oil_trend * 0.8, -0.12, 0.12)
        if info["household_share"] is not None:     # split company: only its bulk side follows oil
            w += clamp(oil_trend * 0.8 * (1 - info["household_share"]), -0.08, 0.08)
        if info["sector"] == "Automotive":
            w -= clamp(oil_trend * 0.4, -0.06, 0.06)
        if info["sector"] in ("Utilities", "Software") and hikes > 0:
            w -= 0.04
        if info["sector"] == "Banking" and hikes > 0:
            w += 0.04
        if abs(w) >= 0.03:
            weights[t] = clamp(w, -0.15, 0.2)
            reasons[t] = "macro: business survey %.1f, %s" % (pmi, phase)
    a.memory["phase"] = phase
    return weights, index_w, reasons


STRATEGIES = {"value": value_targets, "momentum": momentum_targets, "event": event_targets, "macro": macro_targets}
REBALANCE_EVERY = {"value": 2, "momentum": 1, "event": 1, "macro": 2}


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------
def _position_value(state: GameState, a: Account, t: str) -> float:
    p = state.companies[t].price
    return (a.longs.get(t, 0.0) - a.shorts.get(t, 0.0)) * p


def rebalance(state: GameState, a: Account, targets: Dict[str, float], index_w: float,
              reasons: Dict[str, str]) -> List[str]:
    notes = []
    eq = accounts.equity(state, a)
    if eq <= 0:
        return notes
    # Free up cash for trading
    if a.tbills > 0:
        accounts.sell_tbills(state, a, a.tbills)
    # Keep total exposure within 1.5x equity
    gross = sum(abs(w) for w in targets.values()) + index_w
    if gross > 1.5:
        scale = 1.5 / gross
        targets = {t: w * scale for t, w in targets.items()}
        index_w *= scale
    v = PublicView(state)
    plans = []
    for t in state.companies:
        cur = _position_value(state, a, t) / eq
        limit = position_limit(v, t)
        tgt = clamp(targets.get(t, 0.0), -limit, limit)
        if abs(tgt - cur) < TRADE_THRESHOLD and not (tgt == 0 and abs(cur) > 1e-9):
            continue
        plans.append((abs(tgt) < abs(cur) or tgt * cur < 0, t, cur, tgt))
    plans.sort(key=lambda x: not x[0])     # reductions first
    for _, t, cur, tgt in plans:
        price = state.companies[t].price
        if cur > 0 and tgt < cur:
            shares = min(a.longs.get(t, 0.0), (cur - max(tgt, 0.0)) * eq / price)
            ok, msg = accounts.sell(state, a, t, shares)
            if ok:
                notes.append("%s sold %s (%s)" % (a.name, t, reasons.get(t, "exit")))
            cur = max(tgt, 0.0) if tgt >= 0 else 0.0
        if cur < 0 and tgt > cur:
            shares = min(a.shorts.get(t, 0.0), (min(tgt, 0.0) - cur) * eq / price)
            ok, msg = accounts.cover(state, a, t, shares)
            if ok:
                notes.append("%s covered %s short (%s)" % (a.name, t, reasons.get(t, "exit")))
            cur = min(tgt, 0.0) if tgt <= 0 else 0.0
        if tgt > cur and tgt > 0:
            dollars = min((tgt - cur) * eq, accounts.buying_power(state, a) * 0.98)
            if dollars > 100:
                ok, msg = accounts.buy(state, a, t, dollars)
                if ok:
                    notes.append("%s bought %s (%s)" % (a.name, t, reasons.get(t, "")))
        elif tgt < cur and tgt < 0:
            dollars = min((cur - tgt) * eq, accounts.buying_power(state, a) * 0.98)
            if dollars > 100:
                ok, msg = accounts.short(state, a, t, dollars)
                if ok:
                    notes.append("%s shorted %s (%s)" % (a.name, t, reasons.get(t, "")))
    cur_index = accounts.index_value(state, a) / eq
    if abs(index_w - cur_index) >= TRADE_THRESHOLD:
        if index_w < cur_index:
            accounts.sell_index(state, a, (cur_index - index_w) * eq)
        else:
            dollars = min((index_w - cur_index) * eq, accounts.buying_power(state, a) * 0.98)
            if dollars > 100:
                accounts.buy_index(state, a, dollars)
    # Park spare cash in T-bills
    if a.cash > 0.01 * eq:
        accounts.buy_tbills(state, a, a.cash - 0.005 * eq)
    return notes


def act(state: GameState, a: Account) -> List[str]:
    """Let one AI fund make its moves for the week. Returns readable notes."""
    if a.bankrupt:
        return []
    v = PublicView(state)
    last = a.memory.get("last_rebalance", -99)
    every = REBALANCE_EVERY.get(a.strategy, 1)
    if state.week - last < every and accounts.margin_ratio(state, a) > 0.4:
        return []
    a.memory["last_rebalance"] = state.week
    targets, index_w, reasons = STRATEGIES[a.strategy](v, a)
    notes = rebalance(state, a, targets, index_w, reasons)
    if notes:
        a.memory["last_notes"] = [state.week, notes]     # shown to chatbot players
    return notes
