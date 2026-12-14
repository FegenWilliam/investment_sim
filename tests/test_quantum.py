"""Quantum Singularity: cash-only, unsellable, outside net worth, weekly coin flip with ramping rates."""
import os
import random
import tempfile

import helpers  # noqa: F401
from investsim import accounts, handoff, quantum
from investsim.engine import new_game
from investsim.save import load_game, save_game


def fresh():
    g = new_game(["P"], weeks=60, seed=5, ai=False)
    return g, g.state, g.state.accounts[0]


def test_buy_is_cash_only_and_leaves_net_worth():
    g, st, a = fresh()
    before = accounts.equity(st, a)
    ok, _ = quantum.buy(st, a, 3)
    assert ok and a.qs_units == 3
    assert abs(accounts.equity(st, a) - (before - 3000)) < 1e-6, "units are not counted in net worth"
    assert accounts.buying_power(st, a) == 2 * accounts.equity(st, a)
    for bad in (0, -1, 1.5, float("nan"), float("inf"), None):
        ok, _ = quantum.buy(st, a, bad)
        assert not ok
    ok, _ = quantum.buy(st, a, 1000)
    assert not ok, "no margin"
    assert a.qs_units == 3


def test_flip_gives_or_eats_and_ramps_to_cap():
    g, st, a = fresh()
    quantum.buy(st, a, 10)
    rng = random.Random(1)
    gives = eats = 0
    for _ in range(400):
        give, eat, cash = a.qs_give, a.qs_eat, a.cash
        note = quantum.flip(st, a, rng)
        assert note
        if a.cash > cash:
            gives += 1
            assert abs(a.cash - cash - give * 10000) < 1e-6
            assert a.qs_give == quantum.CAP_RATE or 0.002 - 1e-12 <= a.qs_give - give <= 0.005 + 1e-12
            assert a.qs_eat == eat
        else:
            eats += 1
            assert abs(cash - a.cash - eat * 10000) < 1e-6
            assert a.qs_eat == quantum.CAP_RATE or 0.002 - 1e-12 <= a.qs_eat - eat <= 0.005 + 1e-12
            assert a.qs_give == give
    assert 150 < gives < 250 and gives + eats == 400
    assert a.qs_give == quantum.CAP_RATE and a.qs_eat == quantum.CAP_RATE


def test_no_units_no_flip_and_ai_untouched():
    g = new_game(["P"], weeks=20, seed=3, ai=True)
    for _ in range(10):
        g.step()
    for a in g.state.accounts:
        assert a.qs_units == 0 and a.qs_give == quantum.START_RATE and a.qs_last == 0.0


class Tails(random.Random):
    def random(self):
        return 0.9


def test_weekly_step_flips():
    g, st, a = fresh()
    quantum.buy(st, a, 5)
    for _ in range(3):
        report = g.step()
        assert a.qs_last != 0.0
        assert any(n.startswith(quantum.NAME) for n in report["dividends"]["P"])


def test_an_eat_can_bankrupt():
    g, st, a = fresh()
    quantum.buy(st, a, 100)            # all $100k in: net worth is 0
    quantum.flip(st, a, Tails())
    assert a.cash == -2000.0
    accounts.enforce_margin(st, a)
    assert a.bankrupt


def test_save_round_trip_and_chatbot_order():
    g, st, a = fresh()
    ok, _ = quantum.buy(st, a, 2)
    g.step()
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "s.json")
        save_game(g, path)
        b = load_game(path).state.accounts[0]
    assert (b.qs_units, b.qs_give, b.qs_eat, b.qs_last) == (a.qs_units, a.qs_give, a.qs_eat, a.qs_last)
    text = "WEEK %d\nquantum buy 3\nEND\n" % st.week
    tickers = list(st.companies)
    orders, notes, errors, wk, end = handoff.parse_orders(text, st.week, tickers)
    assert not errors
    out = handoff.execute(st, a, orders)
    assert out[0].startswith("DONE") and a.qs_units == 5
    for bad in ("quantum buy 1.5", "quantum sell 1", "quantum buy", "quantum buy all"):
        _, _, errors, _, _ = handoff.parse_orders("WEEK %d\n%s\nEND\n" % (st.week, bad), st.week, tickers)
        assert errors, bad
