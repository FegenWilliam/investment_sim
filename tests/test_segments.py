"""Blue Energy Industries: the split-demand company (bulk vs household mana)."""
import math
import random
import statistics

import helpers  # noqa: F401
from investsim import ai, data, segments
from investsim.engine import new_game
from investsim.public import PublicView


def _play(seed, weeks=104, funds=False, record=None):
    g = new_game([], weeks=weeks, seed=seed, ai=funds)
    st = g.state
    prices = {"BLUE": [st.companies["BLUE"].price], "ENRG": [st.companies["ENRG"].price]}
    shares = []
    while not g.is_over():
        if funds:
            for a in g.ai_funds():
                ai.act(st, a)
        g.step()
        for t in prices:
            prices[t].append(st.companies[t].price)
        shares.append(st.companies["BLUE"].segment["share"])
    return g, prices, shares


def test_blue_in_the_game():
    g = new_game(["P"], weeks=40, seed=11)
    st = g.state
    c = st.companies["BLUE"]
    v = PublicView(st)
    assert abs(c.price - 100.0) < 1e-6
    assert abs(c.segment["share"] - 0.4) < 1e-9 and v.company("BLUE")["household_share"] == 0.4
    assert set(st.ratings["BLUE"]) == set(data.ANALYST_FIRMS)           # covered like any company
    for _, target, _ in st.ratings["BLUE"].values():                    # targets follow the $100 start
        assert 60 < target < 160, target
    assert 0.015 < c.dividend_q * 4 / c.price < 0.04
    assert any("Household Mana Sales" in what for _, t, what in v.calendar(8) if t == "BLUE")
    while not g.is_over():
        g.step()
        assert segments.SHARE_MIN <= c.segment["share"] <= segments.SHARE_MAX
    news = [n.headline for n in st.news if n.ticker == "BLUE"]
    assert sum(segments.SALES_SOURCE in h for h in news) >= 8                  # every 4 weeks
    assert any("household mana" in h and "of profit" in h for h in news)    # results show the split
    assert not any("Industries's" in n.headline for n in st.news)
    assert len(v.mana_sales("BLUE")) >= 8


def test_bulk_and_household_news_move_the_mix():
    g = new_game([], weeks=5, seed=3, ai=False)
    c = g.state.companies["BLUE"]
    s0 = c.segment["share"]
    before = segments.snapshot(c)
    c.core_eps *= 1.10                     # a bulk contract win: household profit unchanged
    c.perceived_core_eps *= 1.10
    segments.attribute(c, before, "wholesale")
    assert abs(c.segment["share"] - s0 / 1.10) < 1e-9
    assert abs(c.segment["pshare"] - s0 / 1.10) < 1e-9
    s1, eps1 = c.segment["share"], c.core_eps
    segments.shock_truth(c, math.log(1.5))          # household demand up 50%
    assert c.segment["share"] > s1
    assert abs(c.core_eps / eps1 - ((1 - s1) + s1 * 1.5)) < 1e-9
    # Bounds: household can take over, but neither side disappears
    for _ in range(40):
        segments.shock_truth(c, 0.5)
    assert c.segment["share"] == segments.SHARE_MAX


def test_household_side_is_defensive():
    g = new_game([], weeks=5, seed=4, ai=False)
    st = g.state
    c = st.companies["BLUE"]
    rng = random.Random(1)
    st.macro.gdp_growth = st.macro.reported_gdp = -0.03
    s0, p0 = c.segment["share"], c.segment["pshare"]
    old_noise = segments.CONSUMER_NOISE
    segments.CONSUMER_NOISE = 0.0
    try:
        for _ in range(26):
            segments.step(st, c, rng)
    finally:
        segments.CONSUMER_NOISE = old_noise
    assert c.segment["share"] > s0 and c.segment["pshare"] > p0      # recession: household share grows
    sp = data.SEGMENTS["BLUE"]
    assert c.econ_beta < (1 - p0) * sp["wholesale"]["econ_beta"] + p0 * sp["consumer"]["econ_beta"]
    assert c.risk < (1 - p0) * sp["wholesale"]["risk"] + p0 * sp["consumer"]["risk"]


def test_a_craze_that_fades_is_not_lasting_value():
    g = new_game([], weeks=5, seed=6, ai=False)
    c = g.state.companies["BLUE"]
    lasting = segments.lasting_core_eps(c)
    segments.shock_truth(c, 0.12)
    c.segment["fad"] += 0.12
    assert c.core_eps > lasting * 1.03
    assert abs(segments.lasting_core_eps(c) / lasting - 1) < 0.002     # insiders see through it
    rng = random.Random(2)
    old_noise = segments.CONSUMER_NOISE
    segments.CONSUMER_NOISE = 0.0
    try:
        for _ in range(60):
            segments.step(g.state, c, rng)
    finally:
        segments.CONSUMER_NOISE = old_noise
    assert abs(c.segment["fad"]) < 0.002


def test_split_balance():
    """A bit more volatile than ENRG, normal returns, household takes over now and then."""
    vols, envs, rets, took_over = [], [], [], 0
    for seed in range(60):
        _, prices, shares = _play(900 + seed)
        for t, out in (("BLUE", vols), ("ENRG", envs)):
            r = [math.log(b / a) for a, b in zip(prices[t], prices[t][1:])]
            out.append(statistics.pstdev(r) * math.sqrt(52))
        rets.append(math.log(prices["BLUE"][-1] / prices["BLUE"][0]) / 2)
        took_over += max(shares) > 0.5
    vol, env = statistics.mean(vols), statistics.mean(envs)
    assert env < vol < env + 0.08 and 0.22 < vol < 0.33, (vol, env)
    assert -0.05 < statistics.mean(rets) < 0.15, statistics.mean(rets)
    assert 2 <= took_over <= 20, took_over          # about 1 game in 6 (5-17% across seed sets)


def test_fading_crazes_is_not_free_money():
    """After household news the stock drifts a little (the edge is a tendency), never a lot."""
    seen = []
    real = segments._household_news

    def spy(state, c, rng):
        kind = real(state, c, rng)
        if state.week >= 1:                 # the players' game, not the warm-up
            seen.append((state.week, kind))
        return kind
    segments._household_news = spy
    after = {"craze": [], "scare": [], "up": [], "down": []}
    drift = []
    try:
        for seed in range(60):
            seen.clear()
            _, prices, _ = _play(1300 + seed)
            p = prices["BLUE"]                     # p[w] = close of week w (p[0] = start)
            drift.append(math.log(p[-1] / p[0]) / 104 * 8)
            for week, kind in seen:
                if week + 8 < len(p):
                    after[kind].append(math.log(p[week + 8] / p[week]))
    finally:
        segments._household_news = real
    base = statistics.mean(drift)
    for kind, moves in after.items():
        assert len(moves) > 50, kind
        assert abs(statistics.mean(moves) - base) < 0.04, (kind, statistics.mean(moves), base)
