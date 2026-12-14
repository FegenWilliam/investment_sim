"""Trading, margin and account bookkeeping (same rules for players and AI funds).

* Buying more than your cash uses a margin loan (negative cash), charged at the
  policy rate + 2.5%.
* Gross exposure (longs + shorts + index fund) may be at most 2x your equity.
* If equity falls below 25% of gross exposure you are margin-called: positions are
  cut until equity is back to 35% of exposure. Equity at or below zero = bankrupt.
* Every trade pays half the bid/ask spread plus a size-dependent impact, and
  nudges the price (the nudge fades over the following weeks).
"""
import math
from typing import Dict, List, Tuple

from . import data
from .market import update_price
from .models import Account, Company, GameState

MAX_GROSS_LEVERAGE = 2.0
MAINTENANCE_MARGIN = 0.25
RESTORE_MARGIN = 0.35
MARGIN_SPREAD = 0.025
INDEX_FEE = 0.0005


def long_value(state: GameState, a: Account) -> float:
    return sum(sh * state.companies[t].price for t, sh in a.longs.items())


def short_value(state: GameState, a: Account) -> float:
    return sum(sh * state.companies[t].price for t, sh in a.shorts.items())


def index_value(state: GameState, a: Account) -> float:
    return a.index_units * state.index_level


def equity(state: GameState, a: Account) -> float:
    return a.cash + a.tbills + long_value(state, a) + index_value(state, a) - short_value(state, a)


def gross_exposure(state: GameState, a: Account) -> float:
    return long_value(state, a) + short_value(state, a) + index_value(state, a)


def buying_power(state: GameState, a: Account) -> float:
    return max(0.0, MAX_GROSS_LEVERAGE * equity(state, a) - gross_exposure(state, a))


def margin_ratio(state: GameState, a: Account) -> float:
    gross = gross_exposure(state, a)
    return equity(state, a) / gross if gross > 0 else float("inf")


def weekly_volume(c: Company) -> float:
    return c.price * c.shares * data.LIQUIDITY[c.liquidity]["weekly_turnover"]


def trade_cost(c: Company, dollars: float) -> float:
    """Fraction of the trade lost to spread and market impact."""
    return data.LIQUIDITY[c.liquidity]["half_spread"] + 0.1 * math.sqrt(abs(dollars) / weekly_volume(c))


def _nudge(state: GameState, c: Company, dollars: float, direction: int) -> None:
    c.sentiment += direction * 0.05 * math.sqrt(abs(dollars) / weekly_volume(c))
    update_price(c, state.macro)


def _log(a: Account, state: GameState, text: str) -> None:
    a.log.append("W%d %s" % (state.week, text))
    a.log = a.log[-40:]


def _valid(amount: float) -> bool:
    return isinstance(amount, (int, float)) and math.isfinite(amount) and amount > 0


def buy(state: GameState, a: Account, ticker: str, dollars: float) -> Tuple[bool, str]:
    if not _valid(dollars):
        return False, "Enter a positive amount."
    c = state.companies.get(ticker)
    if c is None:
        return False, "Unknown ticker %s." % ticker
    if dollars > buying_power(state, a) + 0.01:
        return False, "Not enough buying power (max $%s with 2x leverage)." % "{:,.0f}".format(buying_power(state, a))
    price = c.price * (1 + trade_cost(c, dollars))
    shares = dollars / price
    old = a.longs.get(ticker, 0.0)
    a.cost_basis[ticker] = (a.cost_basis.get(ticker, 0.0) * old + dollars) / (old + shares)
    a.longs[ticker] = old + shares
    a.cash -= dollars
    _nudge(state, c, dollars, +1)
    msg = "Bought %.2f %s at $%.2f ($%s)" % (shares, ticker, price, "{:,.0f}".format(dollars))
    if a.cash < 0:
        msg += " - margin loan now $%s" % "{:,.0f}".format(-a.cash)
    _log(a, state, msg)
    return True, msg


def sell(state: GameState, a: Account, ticker: str, shares: float) -> Tuple[bool, str]:
    owned = a.longs.get(ticker, 0.0)
    if owned <= 0:
        return False, "You don't own %s." % ticker
    if not _valid(shares):
        return False, "Enter a positive number of shares."
    shares = min(shares, owned)
    c = state.companies[ticker]
    price = c.price * (1 - trade_cost(c, shares * c.price))
    proceeds = shares * price
    a.cash += proceeds
    a.longs[ticker] = owned - shares
    if a.longs[ticker] < 1e-6:
        del a.longs[ticker]
        a.cost_basis.pop(ticker, None)
    _nudge(state, c, proceeds, -1)
    msg = "Sold %.2f %s at $%.2f ($%s)" % (shares, ticker, price, "{:,.0f}".format(proceeds))
    _log(a, state, msg)
    return True, msg


def short(state: GameState, a: Account, ticker: str, dollars: float) -> Tuple[bool, str]:
    if not _valid(dollars):
        return False, "Enter a positive amount."
    c = state.companies.get(ticker)
    if c is None:
        return False, "Unknown ticker %s." % ticker
    if dollars > buying_power(state, a) + 0.01:
        return False, "Not enough buying power (max $%s with 2x leverage)." % "{:,.0f}".format(buying_power(state, a))
    shares = dollars / c.price
    price = c.price * (1 - trade_cost(c, dollars))
    old = a.shorts.get(ticker, 0.0)
    a.short_basis[ticker] = (a.short_basis.get(ticker, 0.0) * old + shares * price) / (old + shares)
    a.shorts[ticker] = old + shares
    a.cash += shares * price
    _nudge(state, c, dollars, -1)
    msg = "Shorted %.2f %s at $%.2f ($%s)" % (shares, ticker, price, "{:,.0f}".format(dollars))
    _log(a, state, msg)
    return True, msg


def cover(state: GameState, a: Account, ticker: str, shares: float) -> Tuple[bool, str]:
    owed = a.shorts.get(ticker, 0.0)
    if owed <= 0:
        return False, "You have no short position in %s." % ticker
    if not _valid(shares):
        return False, "Enter a positive number of shares."
    shares = min(shares, owed)
    c = state.companies[ticker]
    price = c.price * (1 + trade_cost(c, shares * c.price))
    cost = shares * price
    a.cash -= cost
    a.shorts[ticker] = owed - shares
    if a.shorts[ticker] < 1e-6:
        del a.shorts[ticker]
        a.short_basis.pop(ticker, None)
    _nudge(state, c, cost, +1)
    msg = "Covered %.2f %s at $%.2f ($%s)" % (shares, ticker, price, "{:,.0f}".format(cost))
    _log(a, state, msg)
    return True, msg


def buy_index(state: GameState, a: Account, dollars: float) -> Tuple[bool, str]:
    if not _valid(dollars):
        return False, "Enter a positive amount."
    if dollars > buying_power(state, a) + 0.01:
        return False, "Not enough buying power."
    units = dollars * (1 - INDEX_FEE) / state.index_level
    a.index_basis = (a.index_basis * a.index_units + dollars) / (a.index_units + units)
    a.index_units += units
    a.cash -= dollars
    msg = "Bought $%s of the Market Index fund" % "{:,.0f}".format(dollars)
    _log(a, state, msg)
    return True, msg


def sell_index(state: GameState, a: Account, dollars: float) -> Tuple[bool, str]:
    if a.index_units <= 0:
        return False, "You don't own the index fund."
    if not _valid(dollars):
        return False, "Enter a positive amount."
    units = min(a.index_units, dollars / state.index_level)
    proceeds = units * state.index_level * (1 - INDEX_FEE)
    a.index_units -= units
    if a.index_units < 1e-9:
        a.index_units = 0.0
        a.index_basis = 0.0
    a.cash += proceeds
    msg = "Sold $%s of the Market Index fund" % "{:,.0f}".format(proceeds)
    _log(a, state, msg)
    return True, msg


def buy_tbills(state: GameState, a: Account, dollars: float) -> Tuple[bool, str]:
    if not _valid(dollars):
        return False, "Enter a positive amount."
    if dollars > a.cash + 0.01:
        return False, "T-bills must be paid with cash (you have $%s)." % "{:,.0f}".format(max(0.0, a.cash))
    dollars = min(dollars, a.cash)
    a.cash -= dollars
    a.tbills += dollars
    msg = "Bought $%s of T-bills" % "{:,.0f}".format(dollars)
    _log(a, state, msg)
    return True, msg


def sell_tbills(state: GameState, a: Account, dollars: float) -> Tuple[bool, str]:
    if not _valid(dollars):
        return False, "Enter a positive amount."
    dollars = min(dollars, a.tbills)
    if dollars <= 0:
        return False, "You don't own T-bills."
    a.tbills -= dollars
    a.cash += dollars
    msg = "Sold $%s of T-bills" % "{:,.0f}".format(dollars)
    _log(a, state, msg)
    return True, msg


def weekly_accrual(state: GameState, a: Account, dividends: Dict[str, float]) -> List[str]:
    """Interest, fees and dividends for one week."""
    notes = []
    rate = state.macro.policy_rate / 100.0
    if a.tbills > 0:
        a.tbills *= 1 + rate / 52.0
    if a.cash < 0:
        interest = -a.cash * (rate + MARGIN_SPREAD) / 52.0
        a.cash -= interest
    fees = sum(sh * state.companies[t].price * state.companies[t].borrow_fee / 52.0 for t, sh in a.shorts.items())
    a.cash -= fees
    for t, dps in dividends.items():
        if dps <= 0:
            continue
        if t in a.longs:
            a.cash += a.longs[t] * dps
            notes.append("Dividend from %s: $%.2f" % (t, a.longs[t] * dps))
        if t in a.shorts:
            a.cash -= a.shorts[t] * dps
            notes.append("Dividend owed on %s short: -$%.2f" % (t, a.shorts[t] * dps))
    return notes


def enforce_margin(state: GameState, a: Account) -> List[str]:
    """Forced liquidation if below maintenance margin; bankruptcy if equity is gone."""
    if a.bankrupt:
        return []
    gross = gross_exposure(state, a)
    eq = equity(state, a)
    actions = []
    if eq <= 0 and (gross > 0 or a.cash < 0):
        close_all(state, a)
        a.bankrupt = True
        return ["%s is BANKRUPT: all positions closed." % a.name]
    if gross <= 0 or eq >= MAINTENANCE_MARGIN * gross:
        return []
    keep = min(1.0, (eq / RESTORE_MARGIN) / gross)
    actions.append("MARGIN CALL for %s: equity %.0f%% of exposure, cutting positions to %.0f%%"
                   % (a.name, eq / gross * 100, keep * 100))
    for t in list(a.longs):
        ok, msg = sell(state, a, t, a.longs[t] * (1 - keep))
        if ok:
            actions.append("  " + msg)
    for t in list(a.shorts):
        ok, msg = cover(state, a, t, a.shorts[t] * (1 - keep))
        if ok:
            actions.append("  " + msg)
    if a.index_units > 0:
        ok, msg = sell_index(state, a, a.index_units * state.index_level * (1 - keep))
        if ok:
            actions.append("  " + msg)
    if a.cash < 0 and a.tbills > 0:
        sell_tbills(state, a, min(a.tbills, -a.cash))
    return actions


def close_all(state: GameState, a: Account) -> None:
    for t in list(a.longs):
        sell(state, a, t, a.longs[t])
    for t in list(a.shorts):
        cover(state, a, t, a.shorts[t])
    if a.index_units > 0:
        sell_index(state, a, a.index_units * state.index_level)
    if a.tbills > 0:
        sell_tbills(state, a, a.tbills)
