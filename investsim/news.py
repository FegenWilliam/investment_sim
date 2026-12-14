"""News feed, rumors and source track records.

Rumors leak from HIDDEN facts: the real outcome of a pending storyline, a
corporate decision management has made but not announced, or how next
quarter's earnings will compare with expectations. Each outlet leaks at its own
rate and accuracy, and also invents stories. When a fact resolves, every rumor
about it is graded, and outlets build a public track record from that.
"""
import random
from typing import Dict, List, Optional

from . import data
from .market import clamp, update_price
from .models import Company, GameState, NewsItem, Rumor

# What a rumor of each kind says. {co} company, {thing} product/drug/field/etc.
RUMOR_TEXT = {
    "earnings": {
        1: ["{co} quarter tracking well ahead of Wall Street numbers",
            "Channel checks point to a strong quarter at {co}",
            "{co} said to be heading for an earnings beat"],
        -1: ["{co} quarter shaping up weaker than analysts expect",
             "Channel checks flag soft demand at {co}",
             "{co} said to be heading for an earnings miss"],
    },
    "lawsuit": {
        1: ["{co} lawyers increasingly confident in {thing} case",
            "Plaintiffs' case against {co} said to be falling apart"],
        -1: ["{co} privately bracing for defeat in {thing} case",
             "Evidence in {thing} case looking bad for {co}"],
    },
    "trial": {
        1: ["Early look at {co}'s {thing} trial data said to be very encouraging",
            "Doctors running {thing} trial impressed by results"],
        -1: ["Safety worries emerge in {co}'s {thing} trial",
             "{co}'s {thing} trial said to be missing its goals"],
    },
    "approval": {
        1: ["Regulators said to be leaning towards approving {co}'s {thing}"],
        -1: ["Regulators said to have serious doubts about {co}'s {thing}"],
    },
    "product": {
        1: ["Early testers rave about {co}'s {thing}",
            "Pre-orders for {co}'s {thing} said to be blowing past targets"],
        -1: ["Testers underwhelmed by {co}'s {thing}",
             "{co}'s {thing} said to be plagued by production problems"],
    },
    "probe": {
        1: ["Regulators said to be close to dropping {co} investigation"],
        -1: ["Regulators said to be preparing a big penalty for {co}"],
    },
    "recall": {
        1: ["{co} recall problem said to be contained"],
        -1: ["{co} recall could be far bigger than disclosed"],
    },
    "contract": {
        1: ["{co} said to be frontrunner for major {thing} contract",
            "{co} in final talks for big {thing} deal"],
        -1: ["{co} said to be losing out on {thing} contract",
             "{thing} deal slipping away from {co}"],
    },
    "discovery": {
        1: ["Drilling crews at {co}'s {thing} report promising signs"],
        -1: ["{co}'s {thing} well said to be coming up dry"],
    },
    "rift": {
        1: ["Survey crews say {co}'s new rift at {thing} is holding steady",
            "Early readings from {co}'s {thing} survey said to be very stable"],
        -1: ["{co}'s new rift at {thing} said to be wobbling in stability tests",
             "Survey crews worried about cracks at {co}'s {thing}"],
    },
    "mana_sales": {
        1: ["Shop checks point to strong household mana sales at {co}",
            "{co}'s household mana sales said to be running hot"],
        -1: ["Shopkeepers say households are buying less of {co}'s mana",
             "{co}'s household mana sales said to be slipping"],
    },
    "inquiry": {
        1: ["Council inquiry said to be leaning towards clearing {co} over the {thing} breach"],
        -1: ["Council inquiry said to blame {co} for the {thing} breach"],
    },
    "craze": {
        1: ["{co}'s household craze said to have real staying power",
            "Repeat buyers keep coming back to {co}, shop data shows"],
        -1: ["{co}'s household craze said to be fizzling",
             "Shops say {co}'s craze buyers are not coming back"],
    },
    "find": {
        1: ["{co} said to be sitting on a legendary find in its {thing}",
            "Divers whisper that {co}'s next {thing} haul is enormous"],
        -1: ["{co}'s latest {thing} said to be a cursed bust",
             "{co} said to be hiding a disaster in its {thing}"],
    },
    "breach_fine": {
        1: ["{co} expected to escape a fine over data breach"],
        -1: ["{co} faces heavy fine over data breach"],
    },
    "integration": {
        1: ["{co}'s {thing} acquisition said to be beating plan"],
        -1: ["{co}'s {thing} integration said to be a mess"],
    },
    "ceo_pick": {
        1: ["Insiders say {co}'s new CEO is an inspired choice"],
        -1: ["Insiders grumble that {co}'s new CEO is out of their depth"],
    },
    "accounting": {
        1: ["{co} expected to be cleared of accounting allegations"],
        -1: ["{co} auditors said to have found problems in the books"],
    },
    # Corporate decisions that management has made but not announced
    "buyback": {
        1: ["{co} board said to be preparing a large share buyback"],
        -1: ["{co} said to be shelving buyback plans"],
    },
    "dividend": {
        1: ["{co} said to be planning a dividend increase"],
        -1: ["{co} said to be weighing a dividend cut"],
    },
    "equity_raise": {
        1: ["{co} said to have enough cash, no share sale needed"],
        -1: ["{co} said to be preparing a share sale to raise cash"],
    },
    "acquisition": {
        1: ["{co} said to be walking away from expensive deal talks"],
        -1: ["{co} in talks for pricey acquisition, sources say"],
    },
    "cost_cut": {
        1: ["{co} preparing major cost-cutting plan"],
        -1: ["{co} said to be ramping up spending"],
    },
    "ceo_exit": {
        1: ["{co} board said to be firmly behind its CEO"],
        -1: ["{co} board said to be losing patience with its CEO"],
    },
    "expansion": {
        1: ["{co} preparing big investment push into {thing}"],
        -1: ["{co} said to be cutting back on {thing} investment"],
    },
}

# Rumor kinds an outlet can invent for each sector
FABRICATION_KINDS = {
    "Pharmaceuticals": ["earnings", "trial", "acquisition", "dividend", "buyback"],
    "Energy": ["earnings", "discovery", "contract", "dividend", "acquisition"],
    "Rare Fantasy Goods": ["find"],
    "Mana Extraction": ["earnings", "rift", "mana_sales", "contract", "dividend", "acquisition"],
}
DEFAULT_FABRICATIONS = ["earnings", "product", "contract", "acquisition", "buyback", "dividend", "equity_raise"]

PREFIX = {
    "measured": ["People familiar with the matter say: ", "Exclusive: "],
    "brisk": ["Sources: ", "Report: "],
    "hype": ["HUGE if true: ", "Forum chatter: ", "Unconfirmed buzz: "],
}


def possessive(name: str, text: str) -> str:
    """"Ironclad Industries' plant", not "Ironclad Industries's plant"."""
    return text.replace(name + "'s", name + "'") if name.endswith("s") else text


def post(state: GameState, kind: str, ticker: Optional[str], headline: str, source: str,
         tone: int = 0, ref: int = 0) -> NewsItem:
    if ticker and ticker in state.companies:
        headline = possessive(state.companies[ticker].name, headline)
    item = NewsItem(week=state.week, kind=kind, ticker=ticker, headline=headline, source=source, tone=tone, ref=ref)
    state.news.append(item)
    return item


def outlet_precision(state: GameState, outlet: str) -> float:
    correct, total = state.outlet_stats.get(outlet, [0, 0])
    return (correct + 1.0) / (total + 2.0)


def init_outlets(state: GameState, rng: random.Random) -> None:
    """Give each outlet a 'last year' track record so the stats mean something from week 1."""
    prior = {"The Ledger": 0.82, "MarketPulse": 0.52, "StreetBuzz": 0.27}
    for outlet in data.OUTLETS:
        total = 40
        correct = sum(1 for _ in range(total) if rng.random() < prior[outlet])
        state.outlet_stats[outlet] = [correct, total]


def _thing_for(c: Company, kind: str, rng: random.Random) -> str:
    if kind in ("lawsuit",):
        return rng.choice(["patent", "class-action", "contract dispute"])
    if kind == "contract":
        return rng.choice(["government", "multi-year supply", "infrastructure"])
    return rng.choice(c.products) if c.products else "new product"


def _make_rumor_headline(state: GameState, outlet: str, c: Company, kind: str, direction: int,
                         thing: str, rng: random.Random) -> str:
    style = data.OUTLETS[outlet]["style"]
    text = possessive(c.name, rng.choice(RUMOR_TEXT[kind][direction]).format(co=c.name, thing=thing))
    return rng.choice(PREFIX[style]) + text


RUMOR_HORIZON = 20     # weeks a rumor has to come true, unless its story has a public date


def _story_deadline(s) -> Optional[int]:
    """The public date a story resolves, if there is one (rumors are judged then)."""
    if s.date_public:
        return s.next_week + 1
    if "verdict_week" in s.params:
        return s.params["verdict_week"] + 1
    return None


def collect_facts(state: GameState) -> List[Dict]:
    """HIDDEN facts that can leak this week. ``deadline`` is public: either the
    story's announced date or None (then the standard horizon applies)."""
    from .corporate import projected_surprise   # avoid import cycle
    facts = []
    for s in state.storylines:
        if s.active and s.fact:
            facts.append({"key": s.fact, "ticker": s.ticker, "dir": s.fact_direction,
                          "kind": s.params.get("rumor_kind", s.kind), "thing": s.params.get("thing", ""),
                          "weight": 1.0, "deadline": _story_deadline(s)})
    for p in state.planned:
        if p.fact:
            facts.append({"key": p.fact, "ticker": p.ticker, "dir": p.fact_direction, "kind": p.kind,
                          "thing": p.params.get("thing", ""), "weight": 0.8,
                          "deadline": state.companies[p.ticker].next_earnings_week + 1 if p.kind == "dividend" else None})
    from .segments import facts as segment_facts
    facts.extend(segment_facts(state))
    for c in state.companies.values():
        weeks_to = c.next_earnings_week - state.week
        if data.SECTORS[c.sector].get("weekly_findings"):
            continue    # nothing hidden to leak
        if 1 <= weeks_to <= 5:
            surprise = projected_surprise(state, c)
            if abs(surprise) > 0.02:
                facts.append({"key": earnings_fact(c), "ticker": c.ticker, "dir": 1 if surprise > 0 else -1,
                              "kind": "earnings", "thing": "", "weight": min(1.5, abs(surprise) * 25),
                              "deadline": c.next_earnings_week + 1})
    return facts


def _has_open(state: GameState, outlet: str, ticker: str, kind: str) -> bool:
    return any(r.outlet == outlet and r.ticker == ticker and r.kind == kind and not r.resolved
               for r in state.rumors)


def earnings_fact(c: Company) -> str:
    return "earn:%s:%d" % (c.ticker, c.quarter_index + 1)


def generate_rumors(state: GameState, rng: random.Random) -> None:
    facts = collect_facts(state)
    for outlet, cfg in data.OUTLETS.items():
        made = 0
        rng.shuffle(facts)
        for f in facts:
            if made >= 3:
                break
            if rng.random() >= cfg["leak_rate"] * f["weight"]:
                continue
            if _has_open(state, outlet, f["ticker"], f["kind"]):
                continue    # outlets don't repeat a story they already ran
            direction = f["dir"] if rng.random() < cfg["accuracy"] else -f["dir"]
            c = state.companies[f["ticker"]]
            thing = f["thing"] or _thing_for(c, f["kind"], rng)
            _publish_rumor(state, outlet, c, f["key"], f["kind"], direction, thing,
                           f["deadline"] or state.week + RUMOR_HORIZON, rng)
            made += 1
        # Made-up stories. Deadlines follow the same public rules as real ones, so
        # a deadline never gives a fabrication away.
        if made < 3 and rng.random() < cfg["fabrication"]:
            c = rng.choice(list(state.companies.values()))
            if data.SECTORS[c.sector].get("weekly_findings") and rng.random() > 0.15:
                continue    # nearly rumor-proof: it publishes its own news every week
            kind = rng.choice(FABRICATION_KINDS.get(c.sector, DEFAULT_FABRICATIONS))
            if _has_open(state, outlet, c.ticker, kind):
                continue
            direction = rng.choice([1, -1])
            real = next((f for f in facts if f["ticker"] == c.ticker and f["kind"] == kind), None)
            if real:                     # a guess about a story that really is pending
                key, deadline = real["key"], real["deadline"] or state.week + RUMOR_HORIZON
            elif kind == "earnings":
                key = earnings_fact(c)   # judged against the real next report
                deadline = c.next_earnings_week + 1
            else:
                key = ""
                deadline = state.week + RUMOR_HORIZON
            _publish_rumor(state, outlet, c, key, kind, direction, _thing_for(c, kind, rng), deadline, rng)


def _publish_rumor(state, outlet, c, key, kind, direction, thing, deadline, rng) -> None:
    rid = state.new_id()
    headline = _make_rumor_headline(state, outlet, c, kind, direction, thing, rng)
    state.rumors.append(Rumor(id=rid, week=state.week, outlet=outlet, ticker=c.ticker, fact=key,
                              direction=direction, headline=headline, deadline=deadline, kind=kind))
    post(state, "rumor", c.ticker, headline, outlet, tone=direction, ref=rid)
    # The market half-believes it, in proportion to the outlet's track record
    credibility = outlet_precision(state, outlet)
    c.sentiment = clamp(c.sentiment + direction * (0.002 + 0.01 * credibility), -1.2, 1.2)
    update_price(c, state.macro)


def resolve_fact(state: GameState, key: str, actual_direction: int) -> None:
    """Grade every rumor about a fact that just became public."""
    if not key:
        return
    for r in state.rumors:
        if r.fact == key and not r.resolved:
            r.resolved = True
            r.correct = (r.direction == actual_direction)
            stats = state.outlet_stats.setdefault(r.outlet, [0, 0])
            stats[0] += 1 if r.correct else 0
            stats[1] += 1


def expire_rumors(state: GameState) -> None:
    """A rumor that has not come true by its (public) deadline is judged false,
    whether the outlet made it up or the story is just slow."""
    for r in state.rumors:
        if r.resolved or state.week <= r.deadline:
            continue
        r.resolved = True
        r.correct = False
        stats = state.outlet_stats.setdefault(r.outlet, [0, 0])
        stats[1] += 1


def add_chatter(state: GameState, name: str, text: str) -> None:
    """A player's note to the table (public; the event fund listens)."""
    text = " ".join(text.split())[:200]
    if text:
        state.chatter.append([state.week, name, text, state.new_id()])
        state.chatter = state.chatter[-40:]


def prune(state: GameState, keep_weeks: int = 60) -> None:
    """Keep saves small: drop very old news and resolved rumors."""
    cutoff = state.week - keep_weeks
    state.news = [n for n in state.news if n.week >= cutoff]
    state.rumors = [r for r in state.rumors if not (r.resolved and r.week < cutoff)]
    state.insider_trades = [t for t in state.insider_trades if t.week >= cutoff]
    state.analyst_calls = [a for a in state.analyst_calls if not (a.resolved and a.week < cutoff)]
