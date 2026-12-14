"""Trading rules: leverage cap, margin calls, bankruptcy, bad input."""
import helpers  # noqa: F401
from investsim import accounts
from investsim.engine import new_game


def fresh():
    g = new_game(["P"], weeks=10, seed=11, ai=False)
    return g.state, g.state.accounts[0]


def test_rejects_bad_amounts():
    st, a = fresh()
    for bad in (float("nan"), float("inf"), -5, 0):
        ok, _ = accounts.buy(st, a, "TECH", bad)
        assert not ok
        ok, _ = accounts.short(st, a, "TECH", bad)
        assert not ok
    assert a.cash == 100000.0 and not a.longs


def test_leverage_cap():
    st, a = fresh()
    ok, _ = accounts.buy(st, a, "TECH", 150000)
    assert ok and a.cash < 0
    ok, _ = accounts.buy(st, a, "CHIP", 60000)
    assert not ok, "gross exposure may not exceed 2x equity"
    assert accounts.gross_exposure(st, a) <= 2.0 * accounts.equity(st, a) + 1


def test_trading_costs_money():
    st, a = fresh()
    accounts.buy(st, a, "TECH", 50000)
    accounts.sell(st, a, "TECH", a.longs["TECH"])
    assert 99000 < accounts.equity(st, a) < 100000


def test_margin_call_cuts_positions():
    st, a = fresh()
    accounts.buy(st, a, "TECH", 190000)
    c = st.companies["TECH"]
    c.price *= 0.55
    notes = accounts.enforce_margin(st, a)
    assert notes and "MARGIN CALL" in notes[0]
    eq, gross = accounts.equity(st, a), accounts.gross_exposure(st, a)
    assert eq >= accounts.MAINTENANCE_MARGIN * gross
    assert not a.bankrupt


def test_bankruptcy():
    st, a = fresh()
    accounts.buy(st, a, "TECH", 190000)
    st.companies["TECH"].price *= 0.3
    accounts.enforce_margin(st, a)
    assert a.bankrupt and not a.longs


def test_short_and_cover():
    st, a = fresh()
    ok, _ = accounts.short(st, a, "BANK", 20000)
    assert ok and a.shorts["BANK"] > 0
    ok, _ = accounts.cover(st, a, "BANK", a.shorts["BANK"])
    assert ok and not a.shorts.get("BANK")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
