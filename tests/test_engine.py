"""Engine: determinism, sane prices, no crashes over a long run."""
import math

import helpers  # noqa: F401
from investsim import accounts, ai
from investsim.engine import new_game


def play(seed, weeks):
    g = new_game(["P"], weeks=weeks, seed=seed, ai=True)
    for _ in range(weeks):
        for a in g.ai_funds():
            ai.act(g.state, a)
        g.step()
    return g


def test_same_seed_same_game():
    a, b = play(7, 20), play(7, 20)
    assert [c.price for c in a.state.companies.values()] == [c.price for c in b.state.companies.values()]
    assert [n.headline for n in a.state.news] == [n.headline for n in b.state.news]


def test_different_seeds_differ():
    a, b = play(1, 10), play(2, 10)
    assert [c.price for c in a.state.companies.values()] != [c.price for c in b.state.companies.values()]


def test_long_run_is_sane():
    g = play(3, 104)
    assert g.is_over()
    for c in g.state.companies.values():
        assert math.isfinite(c.price) and c.price > 0
        weekly = [c.price_history[i] / c.price_history[i - 1] - 1 for i in range(1, len(c.price_history))]
        if c.ticker == "OOTW":      # lottery stock: jackpots allowed, losses capped at 33%
            assert min(weekly) > -0.34, c.ticker
            continue
        assert max(abs(r) for r in weekly) < 0.6, c.ticker
    for a in g.state.accounts:
        assert math.isfinite(accounts.equity(g.state, a))


def test_warmup_gives_history():
    g = new_game(["P"], weeks=10, seed=5)
    st = g.state
    assert st.week == 1
    for c in st.companies.values():
        assert len(c.price_history) >= 40
        assert c.earnings, "every company should have reported during the warm-up"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
