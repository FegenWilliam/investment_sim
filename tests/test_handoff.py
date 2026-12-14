"""The chatbot handoff: briefing files out, orders.txt in."""
import os
import tempfile

import helpers  # noqa: F401
from investsim import handoff
from investsim.engine import new_game
from investsim.ui import UI


def _setup():
    g = new_game(["Bot"], weeks=10, seed=3, ai=False)
    a = g.state.account("Bot")
    a.chatbot = True
    root = tempfile.mkdtemp()
    return g, a, root, handoff.folder("Bot", root)


def _orders(d, text):
    with open(os.path.join(d, "orders.txt"), "w") as f:
        f.write(text)


def test_parse_orders():
    tickers = ["TECH", "BANK"]
    orders, notes, errors, week, end = handoff.parse_orders(
        "WEEK 4\nnote hi\nbuy tech 5k\nsell BANK 50%  # trim\nindex buy all\ntbills sell 1000\nEND\n", 4, tickers)
    assert not errors and week == 4 and end and notes == ["hi"]
    assert [(o.action, o.ticker, o.amount) for o in orders][:2] == [("buy", "TECH", "5k"), ("sell", "BANK", "50%")]
    _, _, errors, _, _ = handoff.parse_orders("WEEK 4\nbuy FOO 5\nsell TECH max\nbuy TECH -3\nfly away\nEND", 4, tickers)
    assert len(errors) == 4
    _, _, errors, _, _ = handoff.parse_orders("buy TECH 5\nEND", 4, tickers)
    assert any("WEEK" in e for e in errors)


def test_briefing_and_orders_round_trip():
    g, a, root, d = _setup()
    ui = UI(g)
    handoff.write_turn(ui, a, root=root)
    for name in ("README.md", "turn.md", "companies.md"):
        assert os.path.exists(os.path.join(d, name))

    # not finished yet (no END): nothing happens
    _orders(d, "WEEK %d\nbuy TECH 10000\n" % g.state.week)
    assert handoff.try_orders(g.state, a, root)[0] == "none"

    # a mistake rejects the whole file
    _orders(d, "WEEK %d\nbuy TECH 10000\nbuy NOPE 5\nEND\n" % g.state.week)
    assert handoff.try_orders(g.state, a, root)[0] == "rejected"
    assert not a.longs and os.path.exists(os.path.join(d, "orders.rejected.txt"))

    # wrong week is rejected too
    _orders(d, "WEEK %d\nbuy TECH 10000\nEND\n" % (g.state.week + 1))
    assert handoff.try_orders(g.state, a, root)[0] == "rejected"

    _orders(d, "WEEK %d\nbuy TECH 10000\ntbills buy all\nEND\n" % g.state.week)
    status, lines, _ = handoff.try_orders(g.state, a, root)
    assert status == "done" and a.longs.get("TECH", 0) > 0 and a.tbills > 0 and a.cash < 1
    assert not os.path.exists(os.path.join(d, "orders.txt"))
    with open(os.path.join(d, "results.md")) as f:
        assert "buy TECH 10000" in f.read()

    # next week's briefing carries the results
    g.step()
    handoff.write_turn(ui, a, root=root)
    with open(os.path.join(d, "turn.md"), encoding="utf-8") as f:
        assert "Your last orders" in f.read()


def test_stale_orders_moved_aside():
    g, a, root, d = _setup()
    os.makedirs(d)
    _orders(d, "WEEK %d\nbuy TECH 10000\nEND\n" % (g.state.week - 1))
    handoff.clear_stale(g.state, a, root)
    assert os.path.exists(os.path.join(d, "orders.stale.txt"))
    assert handoff.try_orders(g.state, a, root)[0] == "none"
