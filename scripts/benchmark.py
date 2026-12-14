#!/usr/bin/env python3
"""Headless benchmark: how do the AI funds do against simply holding the index?

    python3 scripts/benchmark.py [games] [weeks]

Also runs a "random trader" as a sanity check (it should lose to the index).
"""
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from investsim import accounts, ai, engine  # noqa: E402
from investsim.models import Account  # noqa: E402


def random_trader(game, a, rng):
    st = game.state
    if rng.random() < 0.5:
        t = rng.choice(list(st.companies))
        if rng.random() < 0.5 and accounts.buying_power(st, a) > 1000:
            accounts.buy(st, a, t, accounts.buying_power(st, a) * 0.2)
        elif a.longs:
            t = rng.choice(list(a.longs))
            accounts.sell(st, a, t, a.longs[t])


def run(games: int, weeks: int):
    results = {name: [] for name, _ in engine.AI_FUNDS}
    results["Random trader"] = []
    index = []
    bankrupt = 0
    for seed in range(1, games + 1):
        game = engine.new_game([], weeks=weeks, seed=seed * 7919)
        st = game.state
        rnd = Account(name="Random trader", cash=100000.0)
        st.accounts.append(rnd)
        rng = random.Random(seed)
        while not game.is_over():
            for a in game.ai_funds():
                ai.act(st, a)
            random_trader(game, rnd, rng)
            game.step()
        index.append(st.index_level / st.start_index - 1)
        for a in st.accounts:
            results[a.name].append(accounts.equity(st, a) / a.starting_cash - 1)
            bankrupt += a.bankrupt
    print("%d games x %d weeks" % (games, weeks))
    print("%-24s %8s %8s %8s %9s" % ("", "mean", "median", "worst", "beat idx"))
    print("%-24s %+7.1f%% %+7.1f%% %+7.1f%%" % ("Index (buy & hold)", statistics.mean(index) * 100,
                                               statistics.median(index) * 100, min(index) * 100))
    for name, r in results.items():
        beat = sum(1 for x, i in zip(r, index) if x > i)
        print("%-24s %+7.1f%% %+7.1f%% %+7.1f%% %6d/%d" % (name, statistics.mean(r) * 100, statistics.median(r) * 100,
                                                          min(r) * 100, beat, games))
    print("bankruptcies:", bankrupt)


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 12, int(sys.argv[2]) if len(sys.argv) > 2 else 104)
