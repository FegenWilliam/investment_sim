"""The public face of the market: everything a player (or AI fund) can know.

Both the UI and the AI funds read the market through ``PublicView``. It never
exposes HIDDEN fields (true earnings power, true growth, management competence,
outlet accuracy settings, the economic regime, hidden storyline outcomes...).
"""
import math
from typing import Dict, List, Optional, Tuple

from . import accounts, analysts, data
from .models import GameState, NewsItem, Rumor, Storyline
from .news import outlet_precision


class PublicView:
    def __init__(self, state: GameState):
        self._st = state

    # -- time ---------------------------------------------------------------
    @property
    def week(self) -> int:
        return self._st.week

    @property
    def tickers(self) -> List[str]:
        return list(self._st.companies)

    # -- prices ---------------------------------------------------------------
    def price(self, t: str) -> float:
        return self._st.companies[t].price

    def history(self, t: str, weeks: int = 52) -> List[float]:
        return self._st.companies[t].price_history[-weeks:]

    def ret(self, t: str, weeks: int, skip: int = 0) -> float:
        h = self._st.companies[t].price_history
        if len(h) < weeks + skip + 1:
            return 0.0
        end = h[-1 - skip]
        start = h[-1 - skip - weeks]
        return end / start - 1.0

    def index_level(self) -> float:
        return self._st.index_level

    def index_ret(self, weeks: int, skip: int = 0) -> float:
        h = self._st.index_history
        if len(h) < weeks + skip + 1:
            return 0.0
        return h[-1 - skip] / h[-1 - skip - weeks] - 1.0

    def volatility(self, t: str, weeks: int = 26) -> float:
        h = self.history(t, weeks + 1)
        if len(h) < 3:
            return 0.03
        r = [math.log(b / a) for a, b in zip(h, h[1:])]
        m = sum(r) / len(r)
        return math.sqrt(sum((x - m) ** 2 for x in r) / len(r))

    # -- company facts ----------------------------------------------------------
    def company(self, t: str):
        c = self._st.companies[t]
        return {"ticker": c.ticker, "name": c.name, "sector": c.sector, "description": c.description,
                "liquidity": data.LIQUIDITY[c.liquidity]["label"], "shares": c.shares,
                "market_cap": c.price * c.shares, "cash": c.cash, "debt": c.debt,
                "ceo": c.management.ceo, "style": c.management.style,
                "ceo_since": c.management.since_week, "next_earnings": c.next_earnings_week,
                "dividend_q": c.dividend_q, "borrow_fee": c.borrow_fee, "short_interest": c.short_interest,
                "cycle_score": data.SECTORS[c.sector]["cycle_score"],
                "weekly_findings": bool(data.SECTORS[c.sector].get("weekly_findings")),
                "cyclicality": data.SECTORS[c.sector]["cyclicality"], "sector_blurb": data.SECTORS[c.sector]["blurb"],
                # split-demand company: household side's share of profit at the last results
                "household_share": c.segment["rshare"] if c.segment else None}

    def mana_sales(self, t: str) -> List[Tuple[int, float]]:
        """Published Household Mana Sales: (week, change on a year ago), oldest first."""
        seg = self._st.companies[t].segment
        return [(w, x) for w, x in seg["sales"]] if seg else []

    def earnings(self, t: str):
        return list(self._st.companies[t].earnings)

    def eps_ttm(self, t: str) -> Optional[float]:
        e = self._st.companies[t].earnings
        if not e:
            return None
        recent = e[-4:]
        return sum(r.eps for r in recent) * 4.0 / len(recent)

    def pe(self, t: str) -> Optional[float]:
        eps = self.eps_ttm(t)
        if eps is None or eps <= 0:
            return None
        return self.price(t) / eps

    def eps_growth(self, t: str) -> Optional[float]:
        """Year-on-year growth of reported EPS (latest quarter vs same quarter last year)."""
        e = self._st.companies[t].earnings
        if len(e) < 5 or e[-5].eps <= 0:
            return None
        return e[-1].eps / e[-5].eps - 1.0

    def last_guidance(self, t: str) -> Optional[float]:
        for r in reversed(self._st.companies[t].earnings):
            return r.guidance
        return None

    def dividend_yield(self, t: str) -> float:
        c = self._st.companies[t]
        return c.dividend_q * 4.0 / c.price

    def last_surprise(self, t: str) -> Tuple[Optional[float], int]:
        """(surprise, weeks ago) of the latest report."""
        e = self._st.companies[t].earnings
        if not e:
            return None, 999
        return e[-1].surprise, self.week - e[-1].week

    # -- analysts ---------------------------------------------------------------
    def ratings(self, t: str) -> Dict[str, list]:
        return {f: list(v) for f, v in self._st.ratings.get(t, {}).items()}

    def consensus(self, t: str):
        return analysts.consensus(self._st, t)

    def analyst_record(self, firm: str) -> Tuple[int, int, float]:
        correct, total = self._st.analyst_stats.get(firm, [0, 0])
        return correct, total, analysts.analyst_precision(self._st, firm)

    # -- news ---------------------------------------------------------------------
    def news(self, weeks: int = 1, ticker: Optional[str] = None, kinds: Optional[List[str]] = None) -> List[NewsItem]:
        out = []
        for n in self._st.news:
            if n.week <= self.week - weeks:
                continue
            if ticker and n.ticker != ticker:
                continue
            if kinds and n.kind not in kinds:
                continue
            out.append(n)
        return out

    def rumors(self, ticker: Optional[str] = None, open_only: bool = True) -> List[Dict]:
        """Rumors with what is publicly known: outlet, claim and whether they came true."""
        out = []
        for r in self._st.rumors:
            if ticker and r.ticker != ticker:
                continue
            if open_only and r.resolved:
                continue
            out.append(self._rumor(r))
        return out

    def _rumor(self, r: Rumor) -> Dict:
        return {"id": r.id, "week": r.week, "outlet": r.outlet, "ticker": r.ticker, "direction": r.direction,
                "headline": r.headline, "resolved": r.resolved, "correct": r.correct, "deadline": r.deadline,
                "precision": outlet_precision(self._st, r.outlet)}

    def rumor(self, rumor_id: int) -> Optional[Dict]:
        """The rumor a news item refers to (news items carry its id in ``ref``)."""
        for r in self._st.rumors:
            if r.id == rumor_id:
                return self._rumor(r)
        return None

    def outlet_record(self, outlet: str) -> Tuple[int, int, float]:
        correct, total = self._st.outlet_stats.get(outlet, [0, 0])
        return correct, total, outlet_precision(self._st, outlet)

    def player_return(self, name: str) -> float:
        """A player's or fund's return since the start (the standings are public)."""
        a = self._st.account(name)
        return accounts.equity(self._st, a) / a.starting_cash - 1.0 if a else 0.0

    def market_return(self) -> float:
        return self._st.index_level / self._st.start_index - 1.0

    def chatter(self, since_week: int, after_id: int = 0) -> List[Tuple[int, str, str, int]]:
        """Players' notes to the table written after ``since_week`` (and after note
        ``after_id``): (week, name, text, id), oldest first."""
        return [(w, n, t, i) for w, n, t, i in self._st.chatter if w > since_week and i > after_id]

    def insider_trades(self, t: str, weeks: int = 13):
        return [x for x in self._st.insider_trades if x.ticker == t and x.week > self.week - weeks]

    def storylines(self, ticker: Optional[str] = None) -> List[Dict]:
        """Ongoing public stories (secret negotiations are not shown)."""
        out = []
        for s in self._st.storylines:
            if not s.active or s.params.get("secret") or (ticker and s.ticker != ticker):
                continue
            out.append({"id": s.id, "kind": s.kind, "ticker": s.ticker, "stage": s.stage, "label": s.label,
                        "date": s.next_week if s.date_public else None, "started": s.started_week})
        return out

    def calendar(self, weeks_ahead: int = 13) -> List[Tuple[int, str, str]]:
        items = []
        for c in self._st.companies.values():
            if c.next_earnings_week <= self.week + weeks_ahead:
                items.append((c.next_earnings_week, c.ticker, "%s quarterly results" % c.name))
            if c.segment and c.segment["next_sales"] <= self.week + weeks_ahead:
                items.append((c.segment["next_sales"], c.ticker, "Household Mana Sales"))
        for s in self.storylines():
            if s["date"] and s["date"] <= self.week + weeks_ahead:
                items.append((s["date"], s["ticker"], s["label"]))
        m = self._st.macro
        items.append((m.next_cb_week, "", "Central Bank rate decision (expected: %.2f%%)" % m.cb_expectation))
        items.append((m.next_data_week, "", "Economic data: growth & inflation"))
        items.append((m.next_pmi_week, "", "Business survey (PMI)"))
        return sorted(items)

    # -- economy -----------------------------------------------------------------
    def macro(self) -> Dict:
        m = self._st.macro
        return {"policy_rate": m.policy_rate, "cb_expectation": m.cb_expectation, "next_cb_week": m.next_cb_week,
                "gdp": m.reported_gdp, "inflation": m.reported_inflation, "oil": m.oil,
                "gdp_history": [list(x) for x in m.gdp_history], "inflation_history": [list(x) for x in m.inflation_history],
                "rate_history": [list(x) for x in m.rate_history], "oil_history": list(m.oil_history[-52:]),
                "next_data_week": m.next_data_week, "pmi": m.pmi,
                "pmi_history": [list(x) for x in m.pmi_history], "next_pmi_week": m.next_pmi_week}
