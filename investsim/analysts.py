"""Sell-side analysts: ratings and price targets with a public track record.

Each firm sees part of the truth (its HIDDEN skill) and partly follows the
crowd. Every rating change is graded 13 weeks later against the index.
"""
import math
import random

from . import data
from .events import kick
from .market import fair_value, true_value
from .models import AnalystCall, Company, GameState
from .news import post

GRADE_AFTER = 13


def _view(state: GameState, c: Company, firm: str, rng: random.Random) -> float:
    cfg = data.ANALYST_FIRMS[firm]
    w = cfg["skill"]
    view = math.exp((1 - w) * math.log(fair_value(c, state.macro)) + w * math.log(true_value(state, c)))
    view *= math.exp(rng.gauss(0, 0.08 * (1 - w)))
    h = cfg["herding"]
    return math.exp((1 - h) * math.log(view) + h * math.log(c.price))


def _rating(target: float, price: float) -> str:
    if target > price * 1.10:
        return "Buy"
    if target < price * 0.93:
        return "Sell"
    return "Hold"


def init_ratings(state: GameState, rng: random.Random) -> None:
    for c in state.companies.values():
        state.ratings[c.ticker] = {}
        for firm in data.ANALYST_FIRMS:
            target = _view(state, c, firm, rng)
            state.ratings[c.ticker][firm] = [_rating(target, c.price), round(target, 2), state.week]
    prior = {"Halvorsen & Pike": 0.66, "Crestmark Securities": 0.52, "Bluefin Partners": 0.40}
    for firm in data.ANALYST_FIRMS:
        total = 30
        correct = sum(1 for _ in range(total) if rng.random() < prior[firm])
        state.analyst_stats[firm] = [correct, total]


def analyst_precision(state: GameState, firm: str) -> float:
    correct, total = state.analyst_stats.get(firm, [0, 0])
    return (correct + 1.0) / (total + 2.0)


def update_ratings(state: GameState, rng: random.Random, reported: set) -> None:
    for c in state.companies.values():
        for firm in data.ANALYST_FIRMS:
            chance = 0.35 if c.ticker in reported else 0.05
            if rng.random() > chance:
                continue
            old_rating, old_target, _ = state.ratings[c.ticker][firm]
            target = _view(state, c, firm, rng)
            rating = _rating(target, c.price)
            state.ratings[c.ticker][firm] = [rating, round(target, 2), state.week]
            if rating == old_rating:
                continue
            up = ["Sell", "Hold", "Buy"].index(rating) > ["Sell", "Hold", "Buy"].index(old_rating)
            post(state, "analyst", c.ticker, "%s %s %s to %s (target $%.0f)" % (
                firm, "upgrades" if up else "downgrades", c.name, rating, target), firm, 1 if up else -1)
            state.analyst_calls.append(AnalystCall(firm=firm, ticker=c.ticker, week=state.week, rating=rating,
                                                   target=target, price=c.price, index_level=state.index_level))
            kick(c, state, (0.012 if up else -0.012) * analyst_precision(state, firm))


def grade_calls(state: GameState) -> None:
    for call in state.analyst_calls:
        if call.resolved or state.week - call.week < GRADE_AFTER:
            continue
        c = state.companies[call.ticker]
        relative = (c.price / call.price) / (state.index_level / call.index_level) - 1.0
        if call.rating == "Buy":
            call.correct = relative > 0
        elif call.rating == "Sell":
            call.correct = relative < 0
        else:
            call.correct = abs(relative) < 0.05
        call.resolved = True
        stats = state.analyst_stats.setdefault(call.firm, [0, 0])
        stats[0] += 1 if call.correct else 0
        stats[1] += 1


def consensus(state: GameState, ticker: str):
    """(average target, counts of Buy/Hold/Sell) — public."""
    ratings = state.ratings.get(ticker, {})
    if not ratings:
        return 0.0, {"Buy": 0, "Hold": 0, "Sell": 0}
    counts = {"Buy": 0, "Hold": 0, "Sell": 0}
    for rating, target, _ in ratings.values():
        counts[rating] += 1
    avg = sum(t for _, t, _ in ratings.values()) / len(ratings)
    return avg, counts
