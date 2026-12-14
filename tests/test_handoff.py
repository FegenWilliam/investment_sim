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

    _orders(d, "WEEK %d\nmemo first\nbuy TECH 10000\ntbills buy all\nEND\n" % g.state.week)
    status, lines, _ = handoff.try_orders(g.state, a, root)
    assert status == "done" and a.longs.get("TECH", 0) > 0 and a.tbills > 0 and a.cash < 1
    assert not os.path.exists(os.path.join(d, "orders.txt"))
    with open(os.path.join(d, "results.md")) as f:
        assert "buy TECH 10000" in f.read()

    # next week's briefing carries the results
    g.step()
    handoff.write_turn(ui, a, root=root)
    with open(os.path.join(d, "turn.md"), encoding="utf-8") as f:
        assert "## Last orders" in f.read()


def test_stale_orders_moved_aside():
    g, a, root, d = _setup()
    os.makedirs(d)
    _orders(d, "WEEK %d\nbuy TECH 10000\nEND\n" % (g.state.week - 1))
    handoff.clear_stale(g.state, a, root)
    assert os.path.exists(os.path.join(d, "orders.stale.txt"))
    assert handoff.try_orders(g.state, a, root)[0] == "none"


def _read(d, name):
    with open(os.path.join(d, name), encoding="utf-8") as f:
        return f.read()


def _news_block(text):
    return text.split("## New since your last turn", 1)[1].split("\n## ", 1)[0]


def test_news_never_repeats_and_files_are_replaced():
    g = new_game(["Bot"], weeks=60, seed=8, ai=True)
    a = g.state.account("Bot")
    root = tempfile.mkdtemp()
    d = handoff.folder("Bot", root)
    ui = UI(g)
    seen = set()
    sizes = []
    for _ in range(40):
        handoff.write_turn(ui, a, root=root)
        text = _read(d, "turn.md")
        lines = [ln for ln in _news_block(text).splitlines()[1:] if ln.startswith("- ") and ln != "- (no news)"]
        for ln in lines:                     # key every item by its own week: "- w12 ..." or this week
            parts = ln.split(" ", 2)
            if parts[1][:1] == "w" and parts[1][1:].lstrip("-").isdigit():
                key = (int(parts[1][1:]), parts[2])
            else:
                key = (g.state.week, ln[2:])
            assert key not in seen, "news shown twice: %r" % (key,)
            seen.add(key)
        sizes.append(len(text) + len(_read(d, "companies.md")))
        _orders(d, "WEEK %d\nmemo week %d\npass\nEND\n" % (g.state.week, g.state.week))
        assert handoff.try_orders(g.state, a, root)[0] == "done"
        g.step()
    # re-briefing the same week (after a load) shows the same news, not a month of it
    handoff.write_turn(ui, a, root=root)
    first = _news_block(_read(d, "turn.md"))
    handoff.write_turn(ui, a, root=root)
    assert _news_block(_read(d, "turn.md")) == first
    assert sorted(os.listdir(d)) == ["README.md", "companies.md", "memo.md", "results.md", "turn.md"]
    assert _read(d, "memo.md") == "week %d\n" % (g.state.week - 1)
    assert max(sizes) < 2.5 * min(sizes)        # steady per-week cost, no growth
