"""Game state. Everything here is a plain dataclass so it can be saved as JSON.

Fields marked HIDDEN are the game's secret truth. The UI and the AI funds must
only use public information (see ``investsim.public``).
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Management:
    ceo: str
    style: str            # public reputation, key of data.MANAGEMENT_STYLES
    competence: float     # HIDDEN 0..1: product quality, deal quality, growth
    honesty: float        # HIDDEN 0..1: low = aggressive accounting, spun guidance
    since_week: int


@dataclass
class EarningsReport:
    week: int
    quarter: str
    eps: float            # reported quarterly EPS
    consensus: float      # analysts' expectation before the report
    surprise: float       # eps / consensus - 1
    guidance: Optional[float]   # annual growth guidance, None if withheld
    guidance_text: str
    dividend: float       # dividend per share declared for the quarter


@dataclass
class Company:
    ticker: str
    name: str
    sector: str
    description: str
    liquidity: str
    shares: float
    price: float
    # --- HIDDEN truth ---
    core_eps: float              # true annual operating earnings power per share (before macro + interest)
    base_growth: float           # long-run organic growth rate
    growth_boost: float          # extra growth from recent events/decisions (decays)
    accounting_inflation: float  # reported earnings overstate truth by this fraction
    # --- public perception (what the market believes) ---
    perceived_core_eps: float
    perceived_growth: float
    sentiment: float             # log gap between price and the market's fair value
    # --- sensitivities (HIDDEN numbers; sector descriptions hint at them) ---
    econ_beta: float
    oil_beta: float
    rate_beta: float
    market_beta: float
    idio_vol: float
    eps_vol: float
    risk: float
    # --- balance sheet (public, in dollars) ---
    cash: float
    debt: float
    dividend_q: float            # quarterly dividend per share
    payout: float                # target share of earnings paid as dividends
    reinvest: float              # share of earnings needed to fund growth
    management: Management
    next_earnings_week: int
    quarter_index: int = 0
    products: List[str] = field(default_factory=list)
    rivals: List[str] = field(default_factory=list)
    price_history: List[float] = field(default_factory=list)
    earnings: List[EarningsReport] = field(default_factory=list)
    reported_cores: List[float] = field(default_factory=list)   # operating EPS the market saw at each report
    borrow_fee: float = 0.005    # annual cost of borrowing shares to short (follows short_interest)
    short_interest: float = 0.02  # share of the stock sold short across the whole market (public)
    disruption_weeks: int = 0    # weeks left of a strike / supply disruption
    disruption_hit: float = 0.0  # share of earnings lost while disrupted
    # Split-demand companies only (segments.py): household vs bulk mix, crazes,
    # sales figures. Empty for everyone else. share/fad/levels are HIDDEN;
    # rshare (last reported mix) and sales (published figures) are public.
    segment: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Macro:
    regime: str                  # HIDDEN: expansion / slowdown / recession / recovery
    regime_weeks: int
    gdp_growth: float            # HIDDEN true annual growth
    inflation: float             # HIDDEN true annual inflation
    policy_rate: float           # public, percent
    oil: float                   # public, $/barrel
    reported_gdp: float          # latest published estimate
    reported_inflation: float
    next_cb_week: int
    next_data_week: int
    cb_expectation: float        # what markets expect at the next meeting
    risk_premium: float = 0.05   # extra return investors demand from stocks (rises when business is gloomy)
    pmi: float = 50.0            # business survey: above 50 = businesses expect growth (leads GDP)
    cb_lean: float = 0.0         # how far the bank's last decision went beyond what public data implied
    next_pmi_week: int = 4
    pmi_history: List[List[float]] = field(default_factory=list)
    sector_demand: Dict[str, float] = field(default_factory=dict)   # HIDDEN sector-wide demand shocks
    gdp_history: List[List[float]] = field(default_factory=list)      # [week, value]
    inflation_history: List[List[float]] = field(default_factory=list)
    rate_history: List[List[float]] = field(default_factory=list)
    oil_history: List[float] = field(default_factory=list)


@dataclass
class Storyline:
    """A multi-stage company event (lawsuit, drug trial, product launch...)."""
    id: int
    kind: str
    ticker: str
    stage: int
    next_week: int               # when the next stage happens
    date_public: bool            # is next_week shown in the calendar?
    label: str                   # public one-line description
    params: Dict[str, Any] = field(default_factory=dict)  # mostly HIDDEN outcome drivers
    started_week: int = 0
    active: bool = True
    fact: str = ""               # key of the hidden fact that can leak as a rumor ("" = none)
    fact_direction: int = 0      # +1 good / -1 bad for the stock


@dataclass
class PlannedAction:
    """A corporate decision management has made but not announced yet."""
    id: int
    ticker: str
    kind: str
    week: int
    params: Dict[str, Any] = field(default_factory=dict)
    fact: str = ""
    fact_direction: int = 0


@dataclass
class NewsItem:
    week: int
    kind: str                    # event, earnings, rumor, analyst, insider, macro, corporate, market
    ticker: Optional[str]
    headline: str
    source: str
    tone: int = 0                # +1 good / -1 bad / 0 neutral, as the headline reads
    ref: int = 0                 # rumor id or storyline id


@dataclass
class Rumor:
    id: int
    week: int
    outlet: str
    ticker: str
    fact: str                    # hidden fact key; "" means the outlet made it up
    direction: int               # what the rumor claims: +1 good / -1 bad
    headline: str
    deadline: int                # public: judged false if it has not come true by this week
    resolved: bool = False
    correct: Optional[bool] = None
    kind: str = ""               # what the rumor is about (earnings, trial, dividend...)


@dataclass
class AnalystCall:
    firm: str
    ticker: str
    week: int
    rating: str                  # Buy / Hold / Sell
    target: float
    price: float
    index_level: float
    resolved: bool = False
    correct: Optional[bool] = None


@dataclass
class InsiderTrade:
    week: int
    ticker: str
    who: str
    action: str                  # buy / sell
    value: float
    planned: bool                # pre-scheduled sale (uninformative) or discretionary


@dataclass
class Account:
    name: str
    is_ai: bool = False
    chatbot: bool = False        # human seat played by an LLM through handoff/ files
    strategy: str = ""
    cash: float = 100000.0
    longs: Dict[str, float] = field(default_factory=dict)
    shorts: Dict[str, float] = field(default_factory=dict)
    cost_basis: Dict[str, float] = field(default_factory=dict)    # avg cost per share (longs)
    short_basis: Dict[str, float] = field(default_factory=dict)   # avg proceeds per share (shorts)
    tbills: float = 0.0
    index_units: float = 0.0
    index_basis: float = 0.0
    qs_units: int = 0            # Quantum Singularity units (never sold, not in net worth)
    qs_give: float = 0.02        # its current give rate
    qs_eat: float = 0.02         # its current eat rate
    qs_last: float = 0.0         # last week's flip (+ gave, - ate)
    bankrupt: bool = False
    starting_cash: float = 100000.0
    net_worth_history: List[float] = field(default_factory=list)
    log: List[str] = field(default_factory=list)                  # trade log (last entries)
    memory: Dict[str, Any] = field(default_factory=dict)          # AI bookkeeping


@dataclass
class GameState:
    week: int
    end_week: int                # 0 = endless
    seed: int
    companies: Dict[str, Company]
    macro: Macro
    accounts: List[Account] = field(default_factory=list)
    storylines: List[Storyline] = field(default_factory=list)
    planned: List[PlannedAction] = field(default_factory=list)
    news: List[NewsItem] = field(default_factory=list)
    rumors: List[Rumor] = field(default_factory=list)
    outlet_stats: Dict[str, List[int]] = field(default_factory=dict)   # outlet -> [correct, resolved]
    ratings: Dict[str, Dict[str, List[Any]]] = field(default_factory=dict)  # ticker -> firm -> [rating, target, week]
    analyst_calls: List[AnalystCall] = field(default_factory=list)
    analyst_stats: Dict[str, List[int]] = field(default_factory=dict)  # firm -> [correct, resolved]
    insider_trades: List[InsiderTrade] = field(default_factory=list)
    chatter: List[List[Any]] = field(default_factory=list)   # player notes: [week, name, text, id]
    start_week: int = 0          # week the players joined (after the warm-up history)
    start_index: float = 1000.0  # index level when the players joined
    index_level: float = 1000.0
    index_history: List[float] = field(default_factory=list)
    next_id: int = 1
    rng_state: List[Any] = field(default_factory=list)

    def new_id(self) -> int:
        self.next_id += 1
        return self.next_id

    def account(self, name: str) -> Optional[Account]:
        for acct in self.accounts:
            if acct.name == name:
                return acct
        return None
