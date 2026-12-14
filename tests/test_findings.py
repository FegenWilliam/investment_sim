"""Out of This World Enterprises: the weekly findings (lottery) stock."""
import math
import random
import statistics

import helpers  # noqa: F401
from investsim import accounts, ai, findings
from investsim.engine import new_game
from investsim.public import PublicView


def test_bulletin_balance():
    """~80% yearly volatility, ~10% a year on average, skewed up, worst week -33%."""
    rng = random.Random(42)
    weeks = [findings.draw_week(rng)[1] for _ in range(300000)]
    vol = statistics.pstdev(weeks) * math.sqrt(52)
    yearly = statistics.mean(math.exp(x) for x in weeks) ** 52 - 1
    m = statistics.mean(weeks)
    skew = statistics.mean((x - m) ** 3 for x in weeks) / statistics.pstdev(weeks) ** 3
    assert 0.74 < vol < 0.86, vol
    assert 0.05 < yearly < 0.17, yearly
    assert 0.3 < skew < 2.0, skew                      # lottery-ish, but not a pure lottery
    assert min(weeks) >= findings.WORST_WEEK - 1e-12
    assert sum(x > 0 for x in weeks) / len(weeks) < 0.5   # most weeks lose a little


def test_only_catastrophes_come_close_to_the_worst_week():
    rng = random.Random(7)
    for _ in range(100000):
        finds, total = findings.draw_week(rng)
        if total < -0.30:
            assert any(k in ("catastrophic", "bad") for k, _, _ in finds)
        assert [abs(i) for _, i, _ in finds] == sorted((abs(i) for _, i, _ in finds), reverse=True)


def test_ootw_in_the_game():
    g = new_game(["P"], weeks=30, seed=5)
    st = g.state
    c = st.companies["OOTW"]
    assert abs(c.price - 500.0) < 1e-6
    assert st.ratings["OOTW"] == {}                      # no analyst covers it
    while not g.is_over():
        old = c.price
        for a in g.ai_funds():
            ai.act(st, a)
        report = g.step()
        items = [n for n in report["news"] if n.kind == "findings"]
        assert len(items) == 4 and items[0].ref == 0       # verdict + 3 finds, every week
        assert c.price >= old * 0.67 - 1e-6
        assert c.core_eps == c.perceived_core_eps          # nothing hidden
    assert not any(s.ticker == "OOTW" for s in st.storylines)
    assert not any(p.ticker == "OOTW" for p in st.planned)
    assert not any(r.ticker == "OOTW" and r.fact and not r.fact.startswith("earn") for r in st.rumors)


def test_ai_funds_keep_it_small():
    for seed in (1, 2, 3):
        g = new_game([], weeks=104, seed=seed)
        st = g.state
        while not g.is_over():
            for a in g.ai_funds():
                ai.act(st, a)
                eq = max(1.0, accounts.equity(st, a))
                w = (a.longs.get("OOTW", 0.0) - a.shorts.get("OOTW", 0.0)) * st.companies["OOTW"].price / eq
                assert abs(w) <= 0.10, (a.name, w)
            g.step()
        v = PublicView(st)
        assert ai.position_limit(v, "OOTW") <= ai.LOTTERY_LIMIT
