"""Quantum Singularity: a permanent coin flip on your cash.

* $1,000 a unit, paid in cash (no margin). It can never be sold and it is NOT
  counted in net worth: buying one costs you $1,000 of net worth for good.
* Every week a coin is flipped for each holder. Heads it GIVES cash, tails it
  EATS cash: the current give or eat rate times $1,000 times your units.
* Both rates start at 2%. Each time a side fires, that side's rate rises by a
  random 0.2%-0.5%, up to 10%. The rates belong to the player, not to a unit,
  so new units start at your current rates.
* An eat can push cash negative (a margin loan): it can margin-call you or,
  with nothing else left, bankrupt you. The AI funds never buy it.
"""
import math
import random
from typing import Optional, Tuple

from .models import Account, GameState

NAME = "Quantum Singularity"
PRICE = 1000.0
START_RATE = 0.02
CAP_RATE = 0.10
STEP_MIN, STEP_MAX = 0.002, 0.005


def _log(a: Account, state: GameState, text: str) -> None:
    a.log.append("W%d %s" % (state.week, text))
    a.log = a.log[-30:]


def buy(state: GameState, a: Account, units: float) -> Tuple[bool, str]:
    if units is None or not math.isfinite(units) or units < 1 or units != int(units) or units > 1e6:
        return False, "Enter a whole number of units (1 or more)."
    units = int(units)
    cost = units * PRICE
    if cost > a.cash + 0.01:
        return False, "%s must be paid with cash: %d unit(s) cost $%s, you have $%s." % (
            NAME, units, "{:,.0f}".format(cost), "{:,.0f}".format(max(0.0, a.cash)))
    a.cash -= cost
    a.qs_units += units
    msg = "Bought %d %s unit(s) for $%s (never sellable, not counted in net worth)" % (
        units, NAME, "{:,.0f}".format(cost))
    _log(a, state, msg)
    return True, msg


def flip(state: GameState, a: Account, rng: random.Random) -> Optional[str]:
    """This week's coin flip for one account. Returns a note, or None if it holds no units."""
    if a.qs_units <= 0 or a.bankrupt:
        a.qs_last = 0.0
        return None
    face = a.qs_units * PRICE
    if rng.random() < 0.5:
        rate = a.qs_give
        amount = rate * face
        a.qs_give = min(CAP_RATE, a.qs_give + rng.uniform(STEP_MIN, STEP_MAX))
        word = "GAVE"
    else:
        rate = a.qs_eat
        amount = -rate * face
        a.qs_eat = min(CAP_RATE, a.qs_eat + rng.uniform(STEP_MIN, STEP_MAX))
        word = "ATE"
    a.cash += amount
    a.qs_last = amount
    return "%s %s $%s (%.1f%%). Next: give %.1f%% / eat %.1f%%" % (
        NAME, word, "{:,.0f}".format(abs(amount)), rate * 100, a.qs_give * 100, a.qs_eat * 100)


def status(a: Account) -> str:
    face = a.qs_units * PRICE
    return "%d unit(s): next flip gives $%s (%.1f%%) or eats $%s (%.1f%%), 50/50" % (
        a.qs_units, "{:,.0f}".format(a.qs_give * face), a.qs_give * 100,
        "{:,.0f}".format(a.qs_eat * face), a.qs_eat * 100)
