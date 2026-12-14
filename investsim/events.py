"""Company storylines: multi-stage events with their own mechanics.

Each kind of event plays out differently:

* lawsuit          filed -> (judge ruling) -> verdict on a public date; cash hit if lost
* product_launch   announced -> launch reviews -> sales figures that change real growth
* clinical_trial   readout on a public date (binary) -> regulator decision
* regulatory_probe opened -> resolves on an unknown date: cleared / fined / sanctioned
* recall           announced (market over-reacts) -> contained or expands
* ceo_departure    exit -> new CEO with a different management style and skill
* contract         secret negotiation (only rumors) -> won or lost
* supply_disruption / strike   earnings lost while it lasts, then recovery
* cyber_breach     disclosure (over-reaction) -> possible fine later
* discovery        drilling results on a public date (energy)
* short_report     short seller attacks -> restatement or vindication
* activist         investor takes a stake -> pushes for buybacks/cost cuts
* integration      follow-up to an acquisition: did the deal work?

Numbers in headlines (fines, damages, costs) are the real effects.
"""
import math
import random
from typing import Optional

from . import data
from .market import borrow_fee_for, clamp, fair_value, reprice, true_value, update_price
from .models import Company, GameState, Management, Storyline
from .news import post, resolve_fact

COMPANY_SOURCE = "Company news"


def money(x: float) -> str:
    x = abs(x)
    if x >= 1e9:
        return "$%.1fB" % (x / 1e9)
    return "$%.0fM" % (x / 1e6)


def market_cap(c: Company) -> float:
    return c.price * c.shares


def stake(c: Company, x: float) -> str:
    """A dollar amount with its size next to the company: '$741M (0.4% of its value)'."""
    return "%s (%.1f%% of its value)" % (money(x), abs(x) / market_cap(c) * 100)


def kick(c: Company, state: GameState, amount: float) -> None:
    """Pure mood reaction (fades over the following weeks)."""
    c.sentiment = clamp(c.sentiment + amount, -1.2, 1.2)
    update_price(c, state.macro)


def pay(c: Company, amount: float) -> None:
    c.cash -= amount
    if c.cash < 0:
        c.debt -= c.cash
        c.cash = 0.0


def new_management(state: GameState, rng: random.Random, style: Optional[str] = None) -> Management:
    return Management(
        ceo="%s %s" % (rng.choice(data.FIRST_NAMES), rng.choice(data.LAST_NAMES)),
        style=style or rng.choice(list(data.MANAGEMENT_STYLES)),
        competence=clamp(rng.gauss(0.5, 0.18), 0.05, 0.95),
        honesty=clamp(rng.gauss(0.65, 0.2), 0.05, 1.0),
        since_week=state.week,
    )


def _story(state: GameState, kind: str, c: Company, next_week: int, date_public: bool, label: str,
           **params) -> Storyline:
    s = Storyline(id=state.new_id(), kind=kind, ticker=c.ticker, stage=0, next_week=next_week,
                  date_public=date_public, label=label, params=dict(params), started_week=state.week)
    state.storylines.append(s)
    return s


def _set_fact(s: Storyline, kind: str, direction: int, thing: str = "") -> None:
    s.fact = "%s:%d:%d" % (kind, s.id, s.stage)
    s.fact_direction = direction
    s.params["rumor_kind"] = kind
    if thing:
        s.params["thing"] = thing


def _close(state: GameState, s: Storyline) -> None:
    if s.fact:
        resolve_fact(state, s.fact, s.fact_direction)
    s.active = False
    s.fact = ""


def _resolve_stage(state: GameState, s: Storyline) -> None:
    """The hidden fact for this stage is now public."""
    if s.fact:
        resolve_fact(state, s.fact, s.fact_direction)
        s.fact = ""


# ---------------------------------------------------------------------------
# Lawsuit
# ---------------------------------------------------------------------------
LAWSUIT_TYPES = {
    "patent": (["Software", "Semiconductors", "Consumer Electronics", "Pharmaceuticals", "Automotive"],
               "{rival} sues {co} for {amt}, claiming {thing} copies its patents"),
    "class action": (None, "Shareholders file {amt} class action against {co} over misleading statements"),
    "antitrust": (["Software", "Banking", "Retail"],
                  "Government files {amt} antitrust suit against {co} over {thing}"),
    "environmental": (["Energy", "Utilities", "Industrials", "Mana Extraction"],
                      "State sues {co} for {amt} over pollution near its {thing} operations"),
    "consumer": (["Retail", "Automotive", "Consumer Electronics", "Banking", "Mana Extraction"],
                 "Consumers sue {co} for {amt} claiming {thing} was mis-sold"),
}


def start_lawsuit(state: GameState, c: Company, rng: random.Random) -> Storyline:
    options = [k for k, (sectors, _) in LAWSUIT_TYPES.items() if sectors is None or c.sector in sectors]
    kind = rng.choice(options)
    claim = market_cap(c) * rng.uniform(0.01, 0.06)
    merit = clamp(rng.uniform(0.15, 0.85) + (0.5 - c.management.honesty) * 0.3, 0.05, 0.95)
    roll = rng.random()
    outcome = "settle" if roll < 0.25 else ("lose" if roll < 0.25 + 0.75 * merit else "win")
    thing = rng.choice(c.products) if c.products else "its business"
    weeks = rng.randint(8, 20)
    text = LAWSUIT_TYPES[kind][1].format(rival=rng.choice(c.rivals or ["a rival"]), co=c.name,
                                         amt=stake(c, claim), thing=thing)
    s = _story(state, "lawsuit", c, state.week + weeks // 2, False,
               "%s lawsuit (%s claim), verdict due week %d" % (kind.capitalize(), money(claim), state.week + weeks),
               claim=claim, outcome=outcome, verdict_week=state.week + weeks, thing=kind)
    _set_fact(s, "lawsuit", -1 if outcome == "lose" else 1, kind)
    post(state, "event", c.ticker, text + ". Verdict expected in week %d." % (state.week + weeks), COMPANY_SOURCE, -1, s.id)
    kick(c, state, -(claim / market_cap(c)) * rng.uniform(0.5, 0.9) - 0.01)
    return s


def advance_lawsuit(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    claim = s.params["claim"]
    if s.stage == 0:
        # Pre-trial ruling: an informative but imperfect signal
        bad = (s.params["outcome"] == "lose")
        signal_bad = bad if rng.random() < 0.75 else not bad
        if signal_bad:
            post(state, "event", c.ticker, "Judge rejects %s's bid to dismiss the %s case; trial goes ahead"
                 % (c.name, s.params["thing"]), "Court filings", -1, s.id)
            kick(c, state, -0.012)
        else:
            post(state, "event", c.ticker, "Judge throws out part of the %s case against %s"
                 % (s.params["thing"], c.name), "Court filings", 1, s.id)
            kick(c, state, 0.012)
        s.stage = 1
        s.next_week = s.params["verdict_week"]
        s.date_public = True
        return
    outcome = s.params["outcome"]
    if outcome == "lose":
        reprice(c, state.macro, lambda: pay(c, claim), immediate=1.0)
        kick(c, state, -0.01)
        post(state, "event", c.ticker, "%s loses %s case, ordered to pay %s" % (c.name, s.params["thing"], stake(c, claim)),
             "Court filings", -1, s.id)
    elif outcome == "settle":
        cost = claim * 0.35
        reprice(c, state.macro, lambda: pay(c, cost), immediate=1.0)
        kick(c, state, (claim / market_cap(c)) * 0.35)
        post(state, "event", c.ticker, "%s settles %s case for %s, well below the %s claimed"
             % (c.name, s.params["thing"], stake(c, cost), money(claim)), COMPANY_SOURCE, 1, s.id)
    else:
        kick(c, state, (claim / market_cap(c)) * 0.7 + 0.01)
        post(state, "event", c.ticker, "%s wins %s case; %s claim dismissed" % (c.name, s.params["thing"], money(claim)),
             "Court filings", 1, s.id)
    _close(state, s)


# ---------------------------------------------------------------------------
# Product launch
# ---------------------------------------------------------------------------
def start_product_launch(state: GameState, c: Company, rng: random.Random, product: str = "") -> Storyline:
    product = product or rng.choice(data.SEGMENTS.get(c.ticker, {}).get("consumer_products") or c.products)
    quality = rng.gauss((c.management.competence - 0.5) * 1.2, 1.0)
    weeks = rng.randint(4, 9)
    s = _story(state, "product_launch", c, state.week + weeks, True,
               "%s launch in week %d" % (product, state.week + weeks), product=product, quality=quality)
    _set_fact(s, "product", 1 if quality > 0 else -1, product)
    post(state, "event", c.ticker, "%s unveils %s, on sale in week %d" % (c.name, product, state.week + weeks),
         COMPANY_SOURCE, 1, s.id)

    def hype():
        c.perceived_growth += 0.006
    reprice(c, state.macro, hype, immediate=1.0)
    kick(c, state, 0.01)
    return s


def advance_product_launch(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    q = s.params["quality"]
    product = s.params["product"]
    if s.stage == 0:
        score = q + rng.gauss(0, 0.8)
        if score > 0.8:
            text, tone = "Critics rave about %s's %s: 'best in class'", 1
        elif score > 0.2:
            text, tone = "Solid reviews for %s's %s", 1
        elif score > -0.5:
            text, tone = "Mixed reviews for %s's %s", -1
        else:
            text, tone = "%s's %s panned by reviewers; buyers report glitches", -1
        post(state, "event", c.ticker, text % (c.name, product), "Product reviews", tone, s.id)
        kick(c, state, clamp(0.015 * score, -0.03, 0.03))
        s.stage = 1
        s.next_week = state.week + rng.randint(5, 8)
        s.label = "%s first sales figures due week %d" % (product, s.next_week)
        return
    # Sales figures: the real verdict
    units = max(0.2, 1.0 + 0.35 * q)

    def sales():
        c.growth_boost += 0.012 * q
        c.core_eps *= 1.0 + 0.008 * q
        c.perceived_growth += 0.012 * q * rng.uniform(0.6, 1.0) - 0.006
        c.perceived_core_eps *= 1.0 + 0.008 * q
    reprice(c, state.macro, sales, immediate=0.6)
    if q > 0:
        post(state, "event", c.ticker, "%s sales running %.0f%% above plan, %s says" % (product, (units - 1) * 100, c.name),
             COMPANY_SOURCE, 1, s.id)
    else:
        post(state, "event", c.ticker, "%s sales %.0f%% below plan; %s cuts production" % (product, (1 - units) * 100, c.name),
             COMPANY_SOURCE, -1, s.id)
    _close(state, s)


# ---------------------------------------------------------------------------
# Clinical trial (pharma)
# ---------------------------------------------------------------------------
INDICATIONS = ["heart failure", "lung cancer", "type 2 diabetes", "Alzheimer's disease", "rheumatoid arthritis",
               "severe asthma", "obesity", "migraine"]


def start_clinical_trial(state: GameState, c: Company, rng: random.Random) -> Storyline:
    drug = rng.choice(c.products)
    indication = rng.choice(INDICATIONS)
    p = clamp(rng.uniform(0.35, 0.75) + (c.management.competence - 0.5) * 0.2, 0.1, 0.9)
    success = rng.random() < p
    size = rng.uniform(0.04, 0.10)
    weeks = rng.randint(8, 16)
    s = _story(state, "clinical_trial", c, state.week + weeks, True,
               "%s Phase III results (%s) due week %d" % (drug, indication, state.week + weeks),
               drug=drug, indication=indication, success=success, size=size, thing=drug)
    _set_fact(s, "trial", 1 if success else -1, drug)
    post(state, "event", c.ticker, "%s completes enrolment in Phase III trial of %s for %s; results due week %d"
         % (c.name, drug, indication, state.week + weeks), COMPANY_SOURCE, 0, s.id)
    return s


def advance_clinical_trial(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    drug, size = s.params["drug"], s.params["size"]
    if s.stage == 0:
        if s.params["success"]:
            seen = rng.uniform(0.7, 1.1)    # how well the market sizes the drug

            def good():
                c.growth_boost += size
                c.core_eps *= 1.02
                # The boost fades (a drug's sales peak and then patents expire), so
                # the market prices it mostly as extra earnings, not lasting growth.
                c.perceived_core_eps *= 1.02 * (1 + 1.2 * size * seen)
                c.perceived_growth += 0.25 * size * seen
            reprice(c, state.macro, good, immediate=0.85)
            post(state, "event", c.ticker, "%s's %s hits its main goal in Phase III %s trial, cutting risk by %d%%"
                 % (c.name, drug, s.params["indication"], rng.randint(22, 48)), COMPANY_SOURCE, 1, s.id)
            _resolve_stage(state, s)
            s.stage = 1
            s.next_week = state.week + rng.randint(8, 14)
            s.label = "%s regulatory decision due week %d" % (drug, s.next_week)
            approve = rng.random() < 0.85
            s.params["approve"] = approve
            s.params["seen"] = seen
            _set_fact(s, "approval", 1 if approve else -1, drug)
        else:
            def bad():
                c.growth_boost -= 0.01
                c.core_eps *= 0.97
                c.perceived_growth -= 0.012
                c.perceived_core_eps *= 0.97
                pay(c, market_cap(c) * 0.004)
            reprice(c, state.macro, bad, immediate=1.15)
            post(state, "event", c.ticker, "%s's %s fails Phase III %s trial; %s write-off"
                 % (c.name, drug, s.params["indication"], stake(c, market_cap(c) * 0.004)), COMPANY_SOURCE, -1, s.id)
            _close(state, s)
        return
    if s.params["approve"]:
        def approved():
            c.perceived_growth += 0.01
            c.growth_boost += 0.01
        reprice(c, state.macro, approved, immediate=0.9)
        post(state, "event", c.ticker, "Regulators approve %s's %s" % (c.name, drug), "Regulator", 1, s.id)
    else:
        seen = s.params.get("seen", 0.9)

        def rejected():                   # most of what the trial success added is undone
            c.growth_boost -= size * 0.8
            c.perceived_core_eps /= 1 + 0.8 * 1.2 * size * seen
            c.perceived_growth -= 0.8 * 0.25 * size * seen
        reprice(c, state.macro, rejected, immediate=1.1)
        post(state, "event", c.ticker, "Regulators reject %s's %s, demand another trial" % (c.name, drug),
             "Regulator", -1, s.id)
    _close(state, s)


# ---------------------------------------------------------------------------
# Regulatory probe
# ---------------------------------------------------------------------------
PROBE_TOPICS = {
    "Banking": ["overdraft fees", "money-laundering controls", "mortgage sales practices"],
    "Software": ["how it handles user data", "app store pricing", "AI safety claims"],
    "Pharmaceuticals": ["drug pricing", "marketing to doctors", "a manufacturing plant"],
    "Energy": ["emissions reporting", "pipeline safety"],
    "Mana Extraction": ["rift safety inspections", "how strong it says its home crystals are",
                        "household mana pricing", "its ley line permits"],
    "Utilities": ["price increases", "storm outage response", "safety inspections"],
}


def start_regulatory_probe(state: GameState, c: Company, rng: random.Random) -> Storyline:
    topic = rng.choice(PROBE_TOPICS.get(c.sector, ["its business practices", "safety standards"]))
    bad_bias = (0.5 - c.management.honesty) * 0.4
    roll = rng.random()
    outcome = "cleared" if roll < 0.45 - bad_bias else ("fined" if roll < 0.85 else "sanctioned")
    s = _story(state, "regulatory_probe", c, state.week + rng.randint(10, 24), False,
               "Regulatory investigation into %s (ongoing)" % topic, outcome=outcome, topic=topic)
    _set_fact(s, "probe", 1 if outcome == "cleared" else -1, topic)
    post(state, "event", c.ticker, "Regulators open investigation into %s's %s" % (c.name, topic), "Regulator", -1, s.id)
    kick(c, state, -0.025)
    return s


def advance_regulatory_probe(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    outcome, topic = s.params["outcome"], s.params["topic"]
    if outcome == "cleared":
        post(state, "event", c.ticker, "Regulators close %s investigation with no action" % c.name, "Regulator", 1, s.id)
        kick(c, state, 0.025)
    else:
        fine = market_cap(c) * rng.uniform(0.005, 0.03)
        reprice(c, state.macro, lambda: pay(c, fine), immediate=1.0)
        if outcome == "fined":
            post(state, "event", c.ticker, "%s fined %s over %s" % (c.name, money(fine), topic), "Regulator", -1, s.id)
        else:
            def sanction():
                c.growth_boost -= 0.01
                c.perceived_growth -= 0.01
            reprice(c, state.macro, sanction, immediate=0.8)
            post(state, "event", c.ticker, "%s fined %s and forced to overhaul %s; growth plans hit"
                 % (c.name, money(fine), topic), "Regulator", -1, s.id)
    _close(state, s)


# ---------------------------------------------------------------------------
# Recall
# ---------------------------------------------------------------------------
RECALL_UNITS = {
    "Automotive": ("vehicles", "faulty airbags", "brake software defects", "battery fire risk"),
    "Consumer Electronics": ("devices", "overheating batteries", "faulty chargers"),
    "Pharmaceuticals": ("batches", "contamination", "incorrect dosage labelling"),
    "Retail": ("products", "a food safety scare", "unsafe children's toys"),
    "Semiconductors": ("chips", "a design flaw", "a manufacturing defect"),
    "Industrials": ("machines", "a hydraulic fault", "a safety sensor defect"),
    "Mana Extraction": ("home crystals", "overheating hearth crystals", "crystals that hum all night",
                        "door wards that lock out their owners"),
}


def start_recall(state: GameState, c: Company, rng: random.Random) -> Storyline:
    units, *reasons = RECALL_UNITS.get(c.sector, ("products", "a safety defect"))
    severity = rng.uniform(0.1, 1.0)
    n = rng.choice([80, 150, 300, 600, 1200]) * 1000
    cost = market_cap(c) * 0.004 * (1 + severity)
    expands = rng.random() < severity
    s = _story(state, "recall", c, state.week + rng.randint(2, 5), False, "Recall of %s %s (ongoing)" % ("{:,}".format(n), units),
               severity=severity, expands=expands, units=units, n=n)
    _set_fact(s, "recall", -1 if expands else 1)
    post(state, "event", c.ticker, "%s recalls %s %s over %s; %s charge" % (c.name, "{:,}".format(n), units,
                                                                         rng.choice(reasons), stake(c, cost)),
         COMPANY_SOURCE, -1, s.id)
    reprice(c, state.macro, lambda: pay(c, cost), immediate=1.0)
    kick(c, state, -0.02 - 0.02 * severity)    # the over-reaction
    return s


def advance_recall(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    sev = s.params["severity"]
    if s.params["expands"]:
        cost = market_cap(c) * 0.01 * sev

        def worse():
            pay(c, cost)
            c.growth_boost -= 0.01 * sev
            c.perceived_growth -= 0.01 * sev
        reprice(c, state.macro, worse, immediate=1.0)
        kick(c, state, -0.02)
        post(state, "event", c.ticker, "%s widens recall to %s %s; extra %s charge"
             % (c.name, "{:,}".format(int(s.params["n"] * (2 + 3 * sev))), s.params["units"], stake(c, cost)),
             COMPANY_SOURCE, -1, s.id)
    else:
        kick(c, state, 0.02)
        post(state, "event", c.ticker, "%s says recall is contained; no further costs expected" % c.name,
             COMPANY_SOURCE, 1, s.id)
    _close(state, s)


# ---------------------------------------------------------------------------
# CEO departure
# ---------------------------------------------------------------------------
def start_ceo_departure(state: GameState, c: Company, rng: random.Random, reason: str = "") -> Storyline:
    old = c.management
    reason = reason or rng.choice(["health", "ousted", "conduct", "retire"])
    texts = {
        "health": ("%s CEO %s steps down for health reasons", -0.015),
        "ousted": ("%s board ousts CEO %s after shareholder pressure", 0.01 if old.competence < 0.45 else -0.02),
        "conduct": ("%s CEO %s resigns amid personal conduct investigation", -0.035),
        "retire": ("%s CEO %s to retire; search for successor begins", -0.005),
    }
    text, reaction = texts[reason]
    successor = new_management(state, rng)
    s = _story(state, "ceo_departure", c, state.week + rng.randint(3, 6), False, "CEO search under way",
               style=successor.style, competence=successor.competence, honesty=successor.honesty, ceo=successor.ceo)
    _set_fact(s, "ceo_pick", 1 if successor.competence > 0.5 else -1)
    post(state, "event", c.ticker, text % (c.name, old.ceo), COMPANY_SOURCE, -1 if reaction < 0 else 1, s.id)
    kick(c, state, reaction)
    return s


def advance_ceo_departure(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    c.management = Management(ceo=s.params["ceo"], style=s.params["style"], competence=s.params["competence"],
                              honesty=s.params["honesty"], since_week=state.week)
    reaction = {"disciplined": 0.015, "shareholder_friendly": 0.01, "visionary": 0.005, "empire_builder": -0.01,
                "cautious": 0.0}[c.management.style]
    post(state, "event", c.ticker, "%s names %s as CEO (%s)" % (c.name, c.management.ceo,
                                                             data.MANAGEMENT_STYLES[c.management.style].split(":")[0]),
         COMPANY_SOURCE, 1 if reaction >= 0 else -1, s.id)
    kick(c, state, reaction)
    _close(state, s)


# ---------------------------------------------------------------------------
# Contract (secret negotiation)
# ---------------------------------------------------------------------------
CONTRACT_TEXT = {
    # sector: (what is being negotiated, short name used in rumors)
    "Software": ("a multi-year cloud contract with the Defense Department", "defense cloud"),
    "Semiconductors": ("an exclusive chip supply deal with {rival}", "chip supply"),
    "Energy": ("a 20-year gas supply contract with a European utility", "gas supply"),
    "Mana Extraction": ("a 10-year bulk mana supply deal with the Guild of Lamplighters", "guild supply"),
    "Banking": ("the mandate to run a national pension fund", "pension fund"),
    "Utilities": ("a long-term deal to power a hyperscale data center", "data center power"),
    "Industrials": ("a national high-speed rail contract", "high-speed rail"),
}


def start_contract(state: GameState, c: Company, rng: random.Random) -> Storyline:
    win = rng.random() < 0.45 + (c.management.competence - 0.5) * 0.4
    what, thing = CONTRACT_TEXT.get(c.sector, ("a major multi-year contract", "multi-year"))
    what = what.format(rival=rng.choice(c.rivals or ["a partner"]))
    s = _story(state, "contract", c, state.week + rng.randint(3, 8), False, "", win=win, what=what,
               size=rng.uniform(0.012, 0.04), secret=True)
    _set_fact(s, "contract", 1 if win else -1, thing)
    return s


def advance_contract(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    size = s.params["size"]
    if s.params["win"]:
        def won():
            c.core_eps *= 1 + size
            c.perceived_core_eps *= 1 + size
            c.growth_boost += 0.005
            c.perceived_growth += 0.005
        reprice(c, state.macro, won, immediate=0.8)
        post(state, "event", c.ticker, "%s wins %s, adding about %.1f%% to profits" % (c.name, s.params["what"], size * 100),
             COMPANY_SOURCE, 1, s.id)
    else:
        rival = rng.choice(c.rivals or ["a competitor"])
        post(state, "event", c.ticker, "%s loses out to %s on %s" % (c.name, rival, s.params["what"]), "Press reports", -1, s.id)

        def lost():
            c.perceived_growth -= 0.003
        reprice(c, state.macro, lost, immediate=1.0)
        kick(c, state, -0.01)
    _close(state, s)


# ---------------------------------------------------------------------------
# Supply disruption & strike (temporary loss of earnings)
# ---------------------------------------------------------------------------
DISRUPTION_TEXT = {
    "Semiconductors": "Fire at a key supplier's plant halts {co} chip output",
    "Automotive": "Chip shortage forces {co} to idle three assembly lines",
    "Consumer Electronics": "Component shortage delays {co} shipments",
    "Retail": "Port congestion leaves {co} shelves short ahead of the holidays",
    "Industrials": "Steel shortage slows {co} production",
    "Mana Extraction": "Ley line storm forces {co} to shut three rifts",
}


def _start_disruption(state, c, rng, kind, text, hit, weeks) -> Storyline:
    c.disruption_hit = hit
    s = _story(state, kind, c, state.week + weeks, False, "%s (ongoing)" % text, hit=hit)

    def disrupt():
        c.disruption_weeks = weeks
    reprice(c, state.macro, disrupt, immediate=1.0)
    kick(c, state, -0.02)
    return s


def start_supply_disruption(state: GameState, c: Company, rng: random.Random) -> Storyline:
    text = DISRUPTION_TEXT.get(c.sector, "Supply problems hit {co}").format(co=c.name)
    weeks = rng.randint(4, 12)
    hit = rng.uniform(0.06, 0.2)
    s = _start_disruption(state, c, rng, "supply_disruption", text, hit, weeks)
    post(state, "event", c.ticker, "%s; about %d%% of output affected for an estimated %d weeks"
         % (text, hit * 100, weeks), "Press reports", -1, s.id)
    return s


def start_strike(state: GameState, c: Company, rng: random.Random) -> Storyline:
    weeks = rng.randint(2, 10)
    hit = rng.uniform(0.08, 0.3)
    text = "Workers at %s go on strike over pay" % c.name
    s = _start_disruption(state, c, rng, "strike", text, hit, weeks)
    post(state, "event", c.ticker, "%s; union says %d%% of operations shut" % (text, hit * 100), "Press reports", -1, s.id)
    return s


def advance_disruption(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    c.disruption_weeks = 0
    if s.kind == "strike":
        def wage_deal():
            c.core_eps *= 0.99
            c.perceived_core_eps *= 0.99
        reprice(c, state.macro, wage_deal, immediate=1.0)
        post(state, "event", c.ticker, "%s strike ends with new wage deal" % c.name, COMPANY_SOURCE, 1, s.id)
    else:
        post(state, "event", c.ticker, "%s says production is back to normal" % c.name, COMPANY_SOURCE, 1, s.id)
    kick(c, state, 0.01)
    _close(state, s)


# ---------------------------------------------------------------------------
# Cyber breach
# ---------------------------------------------------------------------------
def start_cyber_breach(state: GameState, c: Company, rng: random.Random) -> Storyline:
    n = rng.choice([3, 8, 20, 45, 90])
    cost = market_cap(c) * rng.uniform(0.003, 0.012)
    fined = rng.random() < 0.5
    s = _story(state, "cyber_breach", c, state.week + rng.randint(8, 16), False,
               "Regulators reviewing data breach", fined=fined, n=n)
    _set_fact(s, "breach_fine", -1 if fined else 1)
    post(state, "event", c.ticker, "%s discloses hack exposing data of %d million customers; %s cost"
         % (c.name, n, stake(c, cost)), COMPANY_SOURCE, -1, s.id)
    reprice(c, state.macro, lambda: pay(c, cost), immediate=1.0)
    kick(c, state, -0.03)
    return s


def advance_cyber_breach(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    if s.params["fined"]:
        fine = market_cap(c) * rng.uniform(0.004, 0.015)
        reprice(c, state.macro, lambda: pay(c, fine), immediate=1.0)
        post(state, "event", c.ticker, "%s fined %s over data breach" % (c.name, money(fine)), "Regulator", -1, s.id)
    else:
        kick(c, state, 0.015)
        post(state, "event", c.ticker, "Regulators close %s breach review without a fine" % c.name, "Regulator", 1, s.id)
    _close(state, s)


# ---------------------------------------------------------------------------
# Discovery (energy)
# ---------------------------------------------------------------------------
def start_discovery(state: GameState, c: Company, rng: random.Random) -> Storyline:
    field = rng.choice(c.products)
    success = rng.random() < rng.uniform(0.3, 0.6)
    weeks = rng.randint(6, 12)
    mana = c.sector == "Mana Extraction"
    s = _story(state, "discovery", c, state.week + weeks, True,
               "%s results at %s due week %d" % ("Rift stability" if mana else "Drilling", field, state.week + weeks),
               success=success, field=field)
    _set_fact(s, "rift" if mana else "discovery", 1 if success else -1, field)
    if mana:
        text = "%s opens a new rift survey at %s; stability results expected week %d"
    else:
        text = "%s starts exploration drilling at %s; results expected week %d"
    post(state, "event", c.ticker, text % (c.name, field, state.week + weeks), COMPANY_SOURCE, 0, s.id)
    return s


def advance_discovery(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    if s.params["success"]:
        size = rng.uniform(0.03, 0.07)

        def found():
            c.core_eps *= 1 + size
            c.perceived_core_eps *= 1 + size
            c.growth_boost += 0.01
            c.perceived_growth += 0.01
        reprice(c, state.macro, found, immediate=0.8)
        if c.sector == "Mana Extraction":
            post(state, "event", c.ticker, "New rift at %s holds stable: %s adds about %.0f%% to its bulk mana output"
                 % (s.params["field"], c.name, size * 100 / 0.6), COMPANY_SOURCE, 1, s.id)
        else:
            post(state, "event", c.ticker, "%s strikes major find at %s, estimated %d million barrels"
                 % (c.name, s.params["field"], int(size * 8000)), COMPANY_SOURCE, 1, s.id)
    else:
        cost = market_cap(c) * 0.004
        reprice(c, state.macro, lambda: pay(c, cost), immediate=1.0)
        kick(c, state, -0.025)        # the hope of a find that was in the price is gone
        if c.sector == "Mana Extraction":
            text = "%s's new rift at %s fizzles out in testing (harmlessly, mostly); %s written off"
        else:
            text = "%s's %s well comes up dry; %s written off"
        post(state, "event", c.ticker, text % (c.name, s.params["field"], stake(c, cost)), COMPANY_SOURCE, -1, s.id)
    _close(state, s)


# ---------------------------------------------------------------------------
# Short-seller report
# ---------------------------------------------------------------------------
def start_short_report(state: GameState, c: Company, rng: random.Random) -> Storyline:
    guilty = c.accounting_inflation > 0.02
    s = _story(state, "short_report", c, state.week + rng.randint(4, 10), False,
               "Independent review of %s's accounts under way" % c.name, guilty=guilty)
    _set_fact(s, "accounting", -1 if guilty else 1)
    post(state, "event", c.ticker, "%s publishes short report accusing %s of inflating profits; %s 'strongly rejects' claims"
         % (data.SHORT_SELLER, c.name, c.name), data.SHORT_SELLER, -1, s.id)
    kick(c, state, -0.07)
    c.short_interest += 0.10          # hedge funds pile in behind the report
    c.borrow_fee = borrow_fee_for(c.short_interest)
    return s


def advance_short_report(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    if s.params["guilty"]:
        inflation = c.accounting_inflation

        def restate():
            c.perceived_core_eps /= 1 + inflation
            c.accounting_inflation = 0.0
            c.perceived_growth -= 0.01
        reprice(c, state.macro, restate, immediate=1.1)
        kick(c, state, -0.03)
        post(state, "event", c.ticker, "%s restates earnings: past profits overstated by %.0f%%; CFO resigns"
             % (c.name, inflation * 100), COMPANY_SOURCE, -1, s.id)
        _close(state, s)
        if rng.random() < 0.5 and not any(x.active and x.ticker == c.ticker and x.kind == "ceo_departure"
                                          for x in state.storylines):
            start_ceo_departure(state, c, rng, "ousted")
    else:
        kick(c, state, 0.05)
        post(state, "event", c.ticker, "Independent review clears %s's accounts; %s claims rejected"
             % (c.name, data.SHORT_SELLER), COMPANY_SOURCE, 1, s.id)
        _close(state, s)


# ---------------------------------------------------------------------------
# Activist investor
# ---------------------------------------------------------------------------
ACTIVISTS = ["Corsair Capital", "Ridgeback Partners", "Elm Street Value"]


def start_activist(state: GameState, c: Company, rng: random.Random) -> Storyline:
    from .corporate import plan_action
    fund = rng.choice(ACTIVISTS)
    pct = rng.uniform(1.5, 6.0)
    demand = rng.choice(["buyback", "cost_cut"])
    s = _story(state, "activist", c, state.week + rng.randint(4, 8), False,
               "%s campaign at %s" % (fund, c.name), fund=fund, demand=demand)
    post(state, "event", c.ticker, "Activist %s takes %.1f%% stake in %s, demands %s"
         % (fund, pct, c.name, "a big buyback" if demand == "buyback" else "deep cost cuts"), "Regulatory filing", 1, s.id)
    kick(c, state, 0.03)
    plan_action(state, c, demand, s.next_week, rng, forced=True)
    return s


def advance_activist(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    post(state, "event", c.ticker, "%s gives %s a board seat, ending proxy fight" % (c.name, s.params["fund"]),
         COMPANY_SOURCE, 1, s.id)
    kick(c, state, 0.005)
    _close(state, s)


# ---------------------------------------------------------------------------
# Acquisition integration (follow-up created by corporate.execute_action)
# ---------------------------------------------------------------------------
def start_integration(state: GameState, c: Company, rng: random.Random, target: str, quality: float) -> Storyline:
    weeks = rng.randint(13, 26)
    s = _story(state, "integration", c, state.week + weeks, False, "Integrating %s" % target, quality=quality,
               target=target, thing=target)
    _set_fact(s, "integration", 1 if quality > 0 else -1, target)
    return s


def advance_integration(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    q = s.params["quality"]

    def update():
        c.growth_boost += 0.015 * q
        c.core_eps *= 1 + 0.015 * q
        c.perceived_growth += 0.015 * q
        c.perceived_core_eps *= 1 + 0.015 * q
    reprice(c, state.macro, update, immediate=0.7)
    if q > 0:
        post(state, "event", c.ticker, "%s says %s deal is delivering savings ahead of plan" % (c.name, s.params["target"]),
             COMPANY_SOURCE, 1, s.id)
    else:
        post(state, "event", c.ticker, "%s takes charge as %s integration stumbles" % (c.name, s.params["target"]),
             COMPANY_SOURCE, -1, s.id)
    _close(state, s)


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------
STARTERS = {
    "lawsuit": start_lawsuit, "product_launch": start_product_launch, "clinical_trial": start_clinical_trial,
    "regulatory_probe": start_regulatory_probe, "recall": start_recall, "ceo_departure": start_ceo_departure,
    "contract": start_contract, "supply_disruption": start_supply_disruption, "strike": start_strike,
    "cyber_breach": start_cyber_breach, "discovery": start_discovery, "short_report": start_short_report,
    "activist": start_activist,
}
ADVANCERS = {
    "lawsuit": advance_lawsuit, "product_launch": advance_product_launch, "clinical_trial": advance_clinical_trial,
    "regulatory_probe": advance_regulatory_probe, "recall": advance_recall, "ceo_departure": advance_ceo_departure,
    "contract": advance_contract, "supply_disruption": advance_disruption, "strike": advance_disruption,
    "cyber_breach": advance_cyber_breach, "discovery": advance_discovery, "short_report": advance_short_report,
    "activist": advance_activist, "integration": advance_integration,
}

# Only one of these per company at a time
EXCLUSIVE = {"ceo_departure", "supply_disruption", "strike", "short_report", "activist"}


def _run(fn, state: GameState, c: Company, kind: str, target, rng: random.Random) -> None:
    """Run a storyline step; on a split-demand company, book its effect on
    earnings to the side of the business it hits (segments.py)."""
    if not c.segment:
        fn(state, target, rng)
        return
    from . import segments
    before = segments.snapshot(c)
    fn(state, target, rng)
    segments.attribute(c, before, segments.STORY_SIDE.get(kind))


def spawn_storylines(state: GameState, rng: random.Random) -> None:
    for c in state.companies.values():
        active = [s for s in state.storylines if s.active and s.ticker == c.ticker]
        if len(active) >= 3 or rng.random() > 0.035:
            continue
        weights = dict(data.SECTORS[c.sector]["storylines"])
        # The hidden truth shapes what happens
        if "short_report" in weights:
            weights["short_report"] = weights["short_report"] * (6 if c.accounting_inflation > 0.02 else 0.4)
        if "activist" in weights:
            cheap = true_value(state, c) / c.price
            weights["activist"] = weights["activist"] * (4 if cheap > 1.15 else 0.3)
        if "ceo_departure" in weights and c.management.competence < 0.35:
            weights["ceo_departure"] *= 3
        for s in active:
            if s.kind in EXCLUSIVE:
                weights.pop(s.kind, None)
        if c.disruption_weeks > 0:
            weights.pop("strike", None)
            weights.pop("supply_disruption", None)
        kinds = list(weights)
        if not kinds:
            continue
        kind = rng.choices(kinds, weights=[weights[k] for k in kinds])[0]
        _run(STARTERS[kind], state, c, kind, c, rng)


def advance_storylines(state: GameState, rng: random.Random) -> None:
    for s in list(state.storylines):
        if s.active and state.week >= s.next_week:
            _run(ADVANCERS[s.kind], state, state.companies[s.ticker], s.kind, s, rng)
    state.storylines = [s for s in state.storylines if s.active or s.started_week > state.week - 30]
