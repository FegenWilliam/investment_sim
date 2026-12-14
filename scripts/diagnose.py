#!/usr/bin/env python3
"""Headless realism check: measures the things a player would notice.

    python3 scripts/diagnose.py [games] [weeks]

Plays games with the AI funds only and reports:
  * news vs price: how well a stock's move in an earnings week lines up with the
    surprise, and how often the sign is wrong by a lot
  * index weekly moves (overall and when the business survey is very weak)
  * rate expectations: how often the expected next rate flips direction
  * analysts: rating mix, and Holds whose target is far from the price
  * rumors: the same outlet repeating an open story; age of rumors when graded
  * columns that should change: 52w return, epsYoY, borrow fee
"""
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from investsim import ai, engine  # noqa: E402
from investsim.public import PublicView  # noqa: E402


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else float("nan")


def run(games: int, weeks: int):
    earn = []                 # (surprise, log return that week)
    quiet = []                # log returns in weeks with no news on the stock
    idx, idx_weak = [], []    # index weekly returns; when PMI < 42
    flips = expect_n = 0
    reversals = surprises = jumps = 0
    ratings = {"Buy": 0, "Hold": 0, "Sell": 0}
    hold_far = hold_n = 0
    dupes = rumors_n = 0
    graded_age, open_age = [], []
    no_52w = no_yoy = cells = 0
    borrow_values = set()

    for g in range(games):
        game = engine.new_game([], weeks=weeks, seed=1000 + g)
        st = game.state
        v = PublicView(st)
        for t in st.companies:            # week 1 view, what a player sees first
            cells += 1
            no_52w += len(v.history(t, 53)) < 53
            no_yoy += v.eps_growth(t) is None
        prev_exp = prev_cb = None
        seen, graded = set(), set()
        while not game.is_over():
            for a in game.ai_funds():
                ai.act(st, a)
            before = {t: c.price for t, c in st.companies.items()}
            idx0 = st.index_level
            rep = game.step()
            r_idx = st.index_level / idx0 - 1
            idx.append(r_idx)
            if st.macro.pmi < 42:
                idx_weak.append(r_idx)
            touched = {n.ticker for n in rep["news"] if n.ticker}
            for t, c in st.companies.items():
                lr = math.log(c.price / before[t])
                e = c.earnings[-1] if c.earnings else None
                if e and e.week == st.week:
                    earn.append((e.surprise, lr))
                elif t not in touched:
                    quiet.append(lr)
                borrow_values.add(round(c.borrow_fee, 4))
            # expectation flips: expected move changes sign from one week to the next
            m = st.macro
            if m.rate_history and m.rate_history[-1][0] == st.week and len(m.rate_history) > 1:
                move = m.rate_history[-1][1] - m.rate_history[-2][1]
                if prev_cb is not None and abs(m.rate_history[-1][1] - prev_cb) >= 0.25:
                    surprises += 1
                    nxt = m.cb_expectation - m.policy_rate
                    reversals += move != 0 and abs(nxt) >= 0.125 and (move > 0) != (nxt > 0)
            if prev_cb is not None and m.rate_history[-1][0] != st.week and abs(m.cb_expectation - prev_cb) >= 0.5:
                jumps += 1
            prev_cb = m.cb_expectation
            exp_move = m.cb_expectation - m.policy_rate
            if prev_exp is not None and abs(exp_move) >= 0.25 and abs(prev_exp) >= 0.25 \
                    and (exp_move > 0) != (prev_exp > 0):
                flips += 1
            expect_n += 1
            prev_exp = exp_move
            for t, firms in st.ratings.items():
                for rating, target, _ in firms.values():
                    ratings[rating] += 1
                    if rating == "Hold":
                        hold_n += 1
                        hold_far += abs(target / st.companies[t].price - 1) > 0.10
            for r in st.rumors:
                if r.id in seen:
                    continue
                seen.add(r.id)
                rumors_n += 1
                if any(o.outlet == r.outlet and o.ticker == r.ticker and getattr(o, "kind", 1) == getattr(r, "kind", 1)
                       and o.week < r.week and not o.resolved for o in st.rumors):
                    dupes += 1
            for r in st.rumors:
                if r.resolved and r.id not in graded and r.week >= 1:
                    graded.add(r.id)
                    graded_age.append(st.week - r.week)
        open_age += [st.week - r.week for r in st.rumors if not r.resolved]

    print("%d games x %d weeks\n" % (games, weeks))
    s = [x for x, _ in earn]
    r = [y for _, y in earn]
    corr = statistics.correlation(s, r) if hasattr(statistics, "correlation") else float("nan")
    wrong = sum(1 for a, b in earn if abs(a) > 0.02 and a * b < 0 and abs(b) > 0.05)
    big = sum(1 for a, _ in earn if abs(a) > 0.02)
    print("EARNINGS  reports %d | corr(surprise, week return) %.2f | big surprises moving >5%% the wrong way %d/%d"
          % (len(earn), corr, wrong, big))
    print("QUIET WK  stock weekly move: sd %.1f%% | 95th pct |move| %.1f%% | max %.1f%%" % (
        statistics.pstdev(quiet) * 100, pct([abs(x) for x in quiet], 0.95) * 100, max(abs(x) for x in quiet) * 100))
    print("INDEX     weekly sd %.2f%% | 99th pct |move| %.1f%% | PMI<42: sd %.2f%%, moves >4%%: %d of %d weeks" % (
        statistics.pstdev(idx) * 100, pct([abs(x) for x in idx], 0.99) * 100,
        statistics.pstdev(idx_weak) * 100 if len(idx_weak) > 1 else 0, sum(abs(x) > 0.04 for x in idx_weak),
        len(idx_weak)))
    print("RATES     expected-move direction flips week to week: %d (%.1f per 100 weeks) | surprise decisions %d,"
          " next expected move reverses them %d | expectation jumps >=0.5 between meetings %d" % (
              flips, flips / expect_n * 100, surprises, reversals, jumps))
    tot = sum(ratings.values())
    print("ANALYSTS  Buy %.0f%% Hold %.0f%% Sell %.0f%% | Holds with target >10%% from price: %.0f%%" % (
        ratings["Buy"] / tot * 100, ratings["Hold"] / tot * 100, ratings["Sell"] / tot * 100,
        hold_far / max(1, hold_n) * 100))
    print("RUMORS    %d rumors | same outlet repeating an open story: %d | graded age median %d wk, 90th %d wk"
          " | open at end, oldest %d wk" % (rumors_n, dupes, statistics.median(graded_age) if graded_age else 0,
                                            pct(graded_age, 0.9), max(open_age) if open_age else 0))
    print("COLUMNS   week 1: no 52w history %d/%d, no epsYoY %d/%d | distinct borrow fees seen %d" % (
        no_52w, cells, no_yoy, cells, len(borrow_values)))


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 10, int(sys.argv[2]) if len(sys.argv) > 2 else 52)
