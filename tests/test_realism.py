"""Regression tests for things a player noticed while playing: noisy index, rate
expectations that contradict the last decision, columns that never change,
stale analyst ratings, repeated or never-ending rumors, and table talk."""
import math
import os
import statistics
import tempfile

import helpers  # noqa: F401
from investsim import accounts, ai, analysts, handoff, news
from investsim.engine import new_game
from investsim.public import PublicView
from investsim.ui import UI


def _run(seed, weeks, funds=True):
    g = new_game(["P"], weeks=weeks, seed=seed, ai=funds)
    return g


def test_index_is_not_too_jumpy():
    moves = []
    for seed in range(6):
        g = _run(100 + seed, 52, funds=False)
        while not g.is_over():
            before = g.state.index_level
            g.step()
            moves.append(g.state.index_level / before - 1)
    sd = statistics.pstdev(moves)
    assert sd < 0.027, "weekly index sd %.2f%% (a broad index is ~2%%)" % (sd * 100)


def test_rate_expectation_follows_the_last_decision():
    """After the bank moves, markets must not expect it to move straight back."""
    reversals = decisions = 0
    for seed in range(10):
        g = _run(200 + seed, 104, funds=False)
        m = g.state.macro
        while not g.is_over():
            g.step()
            hist = m.rate_history
            if hist[-1][0] == g.state.week and len(hist) > 1:
                move = hist[-1][1] - hist[-2][1]
                nxt = m.cb_expectation - m.policy_rate
                if move:
                    decisions += 1
                    reversals += abs(nxt) >= 0.125 and (move > 0) != (nxt > 0)
    assert decisions > 10
    assert reversals <= decisions * 0.05, "%d of %d decisions" % (reversals, decisions)


def test_year_on_year_columns_filled_from_week_one():
    g = _run(5, 10)
    v = PublicView(g.state)
    for t in v.tickers:
        assert len(v.history(t, 53)) == 53, t        # a full year of prices for the 52w return
        assert v.eps_growth(t) is not None or v.earnings(t)[-5].eps <= 0, t


def test_crowded_short_costs_more_to_borrow():
    g = _run(3, 30)
    st = g.state
    c = st.companies["INDU"]
    fee0 = c.borrow_fee
    for a in st.accounts[:3]:
        assert accounts.short(st, a, "INDU", 20000)[0]
    for _ in range(6):
        g.step()
    assert c.borrow_fee > fee0 + 0.01, (fee0, c.borrow_fee)
    fees = {round(x.borrow_fee, 4) for x in st.companies.values()}
    assert len(fees) > 3, "borrow fees should differ between stocks"


def test_ratings_agree_with_their_targets():
    stale = total = 0
    for seed in range(4):
        g = _run(300 + seed, 52, funds=False)
        st = g.state
        while not g.is_over():
            g.step()
            for t, firms in st.ratings.items():
                for rating, target, _ in firms.values():
                    total += 1
                    stale += analysts._stale(rating, target, st.companies[t].price)
    assert stale / total < 0.12, "%.0f%% of ratings contradict their own target" % (stale / total * 100)


def test_better_analysts_have_better_records():
    from investsim import data
    got = {f: [0, 0] for f in data.ANALYST_FIRMS}
    for seed in range(60):     # firm-wide hit rates are noisy: 20 games can flip the order
        g = _run(600 + seed, 104, funds=False)
        st = g.state
        start = {f: list(st.analyst_stats[f]) for f in got}
        while not g.is_over():
            g.step()
        for f in got:
            got[f][0] += st.analyst_stats[f][0] - start[f][0]
            got[f][1] += st.analyst_stats[f][1] - start[f][1]
    rate = {f: c / n for f, (c, n) in got.items()}
    assert rate["Halvorsen & Pike"] > rate["Bluefin Partners"] + 0.02, rate
    assert all(n > 60 * 104 / 13 * 3 for _, n in got.values()), "each firm should get several grades a quarter"


def test_one_drug_trial_does_not_double_a_big_pharma():
    from investsim import events
    moves = []
    original = events.ADVANCERS["clinical_trial"]

    def watch(state, s, rng):
        c = state.companies[s.ticker]
        before = c.price
        original(state, s, rng)
        moves.append(c.price / before - 1)
    events.ADVANCERS["clinical_trial"] = watch
    try:
        for seed in range(15):
            g = _run(700 + seed, 104, funds=False)
            while not g.is_over():
                g.step()
    finally:
        events.ADVANCERS["clinical_trial"] = original
    assert moves and max(moves) < 0.4 and min(moves) > -0.3, (min(moves), max(moves))


def test_outlets_do_not_repeat_open_stories_and_every_rumor_has_a_deadline():
    for seed in range(4):
        g = _run(400 + seed, 52)
        st = g.state
        while not g.is_over():
            for a in g.ai_funds():
                ai.act(st, a)
            g.step()
            open_keys = [(r.outlet, r.ticker, r.kind) for r in st.rumors if not r.resolved]
            assert len(open_keys) == len(set(open_keys)), "an outlet repeated an open story"
            for r in st.rumors:
                if r.week == st.week and r.kind != "earnings":
                    assert r.deadline <= st.week + news.RUMOR_HORIZON + 30   # a public date at most
                if not r.resolved:
                    assert st.week <= r.deadline, "rumor %d outlived its deadline" % r.id


def test_fabrications_and_real_rumors_share_the_deadline_rule():
    """The deadline must not give away which rumors are made up."""
    horizons = {True: set(), False: set()}
    for seed in range(4):
        g = _run(500 + seed, 40, funds=False)
        st = g.state
        while not g.is_over():
            g.step()
            for r in st.rumors:
                if r.week == st.week and r.kind != "earnings":
                    horizons[bool(r.fact)].add(r.deadline - r.week)
    # undated stories, real or made up, all get the same public horizon...
    assert news.RUMOR_HORIZON in horizons[True] and news.RUMOR_HORIZON in horizons[False]
    # ...and the old tell (made-up stories expiring after 8-14 weeks) is gone
    assert not horizons[False] & set(range(8, 15)), horizons[False]


def test_catalyst_listens_to_table_talk():
    g = _run(4, 10)
    st = g.state
    st.rumors.clear()
    st.insider_trades.clear()
    st.news.clear()
    fund = next(a for a in st.accounts if a.strategy == "event")
    news.add_chatter(st, "P", "INDU is overvalued and doomed, I am short. Avoid it.")
    news.add_chatter(st, "P", "Loading up on EnergyPlus, cheap with strong upside.")
    news.add_chatter(st, "P", "Nice weather this week.")
    news.add_chatter(st, fund.name, "TECH is a bubble")           # its own talk does not count
    weights, _, reasons = ai.event_targets(PublicView(st), fund)
    assert weights.get("INDU", 0) < 0 and "talking it down" in reasons["INDU"]
    assert weights.get("ENRG", 0) > 0 and "talking it up" in reasons["ENRG"]
    assert "TECH" not in weights


def test_notes_reach_the_other_chatbot_and_the_week_header_reads_well():
    g = new_game(["Bot", "Other"], weeks=10, seed=3, ai=False)
    st = g.state
    root = tempfile.mkdtemp()
    bot, other = st.account("Bot"), st.account("Other")
    ui = UI(g)
    handoff.write_turn(ui, other, root=root)
    with open(os.path.join(handoff.folder("Other", root), "turn.md")) as f:
        first = f.read()
    assert "weeks -2 to 1" in first and "-2-1" not in first
    handoff.write_turn(ui, bot, root=root)
    with open(os.path.join(handoff.folder("Bot", root), "orders.txt"), "w") as f:
        f.write("WEEK %d\nnote Shorting INDU, it looks expensive.\nEND\n" % st.week)
    assert handoff.try_orders(st, bot, root)[0] == "done"
    g.step()
    handoff.write_turn(ui, other, root=root)
    with open(os.path.join(handoff.folder("Other", root), "turn.md")) as f:
        text = f.read()
    assert "Table talk" in text and "Shorting INDU" in text


def test_write_off_headlines_give_the_size():
    from investsim import events
    g = _run(6, 10, funds=False)
    c = g.state.companies["ENRG"]
    text = events.stake(c, c.price * c.shares * 0.004)
    assert "0.4% of its value" in text


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
