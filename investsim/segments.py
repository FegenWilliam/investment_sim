"""Split-demand companies (Blue Energy Industries).

The company has two businesses and two kinds of news:

* **Bulk** (wholesale): mana sold to guilds, cities and the Council. It behaves
  like an energy company: tied to the economy and oil, and moved by the normal
  storylines (rift surveys, contracts, strikes, probes...).
* **Household** (consumer): mana sold straight to homes. Defensive (households
  keep their hearths lit in a recession) but prone to crazes and scares.

``segment["share"]`` is the household side's share of operating profit. It starts
at 40% and moves with the news: a run of lasting household demand can make it
the bigger half (bounded to 15-85%). The company's sensitivities and risk are a
blend of the two sides weighted by the public mix, so a household-heavy company
swings less and is valued more like a defensive stock.

Household news comes in two flavours that look different on purpose:

* crazes and scares: big, but mostly temporary (HIDDEN: about 3 in 10 stick).
  The market tends to treat them as more lasting than they are.
* lasting shifts (new rules, a rival leaving, a price cap): smaller, and nearly
  always permanent. The market tends to under-react to them at first.

Monthly Household Mana Sales figures are a public, noisy read of the household
side, the same idea as the business survey for the economy. Rumors can leak
them early and insiders know the truth.
"""
import math
import random
from typing import Dict, List, Optional, Tuple

from . import data
from .events import ADVANCERS, EXCLUSIVE, STARTERS, _close, _set_fact, _story, kick, market_cap, money, pay, stake
from .market import CYCLE_SENSITIVITY, borrow_fee_for, clamp, reprice, update_price
from .models import Company, GameState, Storyline
from .news import post, resolve_fact

SALES_SOURCE = "Household Mana Sales"
SHARE_MIN, SHARE_MAX = 0.15, 0.85
FAD_DECAY = 0.08              # a craze loses 8% of what is left each week (half-life ~8 weeks)
CONSUMER_NOISE = 0.016        # HIDDEN weekly wobble of household demand
SALES_EVERY = 4               # weeks between Household Mana Sales releases
SALES_LEARN = 0.6             # share of the gap between belief and truth a release closes

CONSUMER_NEWS_CHANCE = 0.11   # per week: a household craze, scare or lasting shift
MISHAP_CHANCE = 0.065         # per week: a light scandal on the bulk side
CRAZE_LASTS = 0.30            # HIDDEN: chance a craze or scare turns out to be lasting
SHIFT_LASTS = 0.85            # HIDDEN: chance a lasting shift really lasts
CRAZE_BELIEF = 0.55           # how lasting the market assumes a craze is
SHIFT_BELIEF = 0.80           # ... and a lasting shift


def active(c: Company) -> bool:
    return bool(c.segment)


def spec(c: Company) -> Dict:
    return data.SEGMENTS[c.ticker]


def init(c: Company) -> None:
    sp = data.SEGMENTS.get(c.ticker)
    if not sp:
        return
    c.segment = {"share": sp["share"], "pshare": sp["share"], "rshare": sp["share"], "fad": 0.0,
                 "levels": [], "sales": [], "next_sales": 0, "craze_lasting": None, "craze_week": -999}
    blend(c)


def blend(c: Company) -> None:
    """Sensitivities and risk follow the public mix of the two businesses."""
    sp, s = spec(c), c.segment["pshare"]
    for k in ("econ_beta", "oil_beta", "market_beta", "risk"):
        setattr(c, k, (1 - s) * sp["wholesale"][k] + s * sp["consumer"][k])


def _bound(share: float) -> float:
    return clamp(share, SHARE_MIN, SHARE_MAX)


def _grow(share: float, x: float) -> Tuple[float, float]:
    """The household side changes by log ``x``: (factor on total profit, new share)."""
    f = (1 - share) + share * math.exp(x)
    return f, _bound(share * math.exp(x) / f)


def shock_truth(c: Company, x: float) -> None:
    f, c.segment["share"] = _grow(c.segment["share"], x)
    c.core_eps = max(0.05, c.core_eps * f)


def shock_belief(c: Company, x: float) -> None:
    f, c.segment["pshare"] = _grow(c.segment["pshare"], x)
    c.perceived_core_eps = max(0.05, c.perceived_core_eps * f)
    blend(c)


def household_eps(c: Company, perceived: bool = False) -> float:
    if perceived:
        return c.perceived_core_eps * c.segment["pshare"]
    return c.core_eps * c.segment["share"]


def lasting_core_eps(c: Company) -> float:
    """HIDDEN: earnings power without the part of a craze (or scare) that will fade.
    What insiders and good analysts value the company on."""
    if not active(c) or not c.segment["fad"]:
        return c.core_eps
    s = c.segment["share"]
    return c.core_eps * ((1 - s) + s * math.exp(-c.segment["fad"]))


# ---------------------------------------------------------------------------
# Which side a storyline hits (events.py calls these around every storyline step)
# ---------------------------------------------------------------------------
STORY_SIDE = {"recall": "consumer", "product_launch": "consumer", "discovery": "wholesale",
              "contract": "wholesale", "strike": "wholesale", "supply_disruption": "wholesale",
              "regulatory_probe": "wholesale", "lawsuit": "wholesale"}


def snapshot(c: Company) -> Tuple[float, float]:
    return c.core_eps, c.perceived_core_eps


def attribute(c: Company, before: Tuple[float, float], side: Optional[str]) -> None:
    """A storyline changed total earnings power: book the change to one side, so
    the mix moves (the other side's profit is unchanged)."""
    if not active(c) or side not in ("consumer", "wholesale"):
        return
    seg = c.segment
    for key, old, new in (("share", before[0], c.core_eps), ("pshare", before[1], c.perceived_core_eps)):
        if old <= 0 or new <= 0 or abs(new / old - 1) < 1e-9:
            continue
        if side == "wholesale":
            seg[key] = _bound(seg[key] * old / new)
        else:
            seg[key] = _bound(1 - (1 - seg[key]) * old / new)
    blend(c)


def on_earnings(c: Company) -> str:
    """Results show the split between the two sides: the market learns the true mix."""
    seg = c.segment
    seg["pshare"] = seg["rshare"] = seg["share"]
    blend(c)
    return "; %s %.0f%% of profit" % (spec(c)["consumer_name"], seg["share"] * 100)


# ---------------------------------------------------------------------------
# Weekly dynamics
# ---------------------------------------------------------------------------
def step(state: GameState, c: Company, rng: random.Random) -> None:
    """Hidden drift of the two sides. Household demand barely cares about the
    economy, so bad times raise its share and good times lower it."""
    seg, sp, m = c.segment, spec(c), state.macro
    gap = sp["consumer"]["econ_beta"] - sp["wholesale"]["econ_beta"]

    def drift(share: float, gdp: float) -> float:
        lg = math.log(share / (1 - share)) + gap * (gdp - 0.02) * CYCLE_SENSITIVITY / 52.0
        return _bound(1 / (1 + math.exp(-lg)))
    seg["share"] = drift(seg["share"], m.gdp_growth)
    seg["pshare"] = drift(seg["pshare"], m.reported_gdp)
    blend(c)

    fade = seg["fad"] * FAD_DECAY
    seg["fad"] -= fade
    shock_truth(c, rng.gauss(0, CONSUMER_NOISE) - fade)

    seg["levels"].append([state.week, household_eps(c) * c.shares])
    seg["levels"] = seg["levels"][-60:]


def rebase_mix(c: Company, share: float) -> None:
    """Start the players' game from the listed mix (the warm-up wanders)."""
    seg = c.segment
    k = share / seg["share"]
    seg["levels"] = [[w, x * k] for w, x in seg["levels"]]
    seg["share"] = seg["pshare"] = seg["rshare"] = share
    blend(c)


# ---------------------------------------------------------------------------
# Household Mana Sales (public monthly figures)
# ---------------------------------------------------------------------------
def sales_fact(c: Company) -> str:
    return "mana_sales:%s:%d" % (c.ticker, c.segment["next_sales"])


def surprise_gap(c: Company) -> float:
    """HIDDEN: how far real household sales are from what the market believes."""
    return math.log(max(household_eps(c), 1e-9) / max(household_eps(c, True), 1e-9))


def facts(state: GameState) -> List[Dict]:
    out = []
    for c in state.companies.values():
        if not active(c):
            continue
        weeks_to = c.segment["next_sales"] - state.week
        gap = surprise_gap(c)
        if 1 <= weeks_to <= 3 and abs(gap) > 0.03:
            out.append({"key": sales_fact(c), "ticker": c.ticker, "dir": 1 if gap > 0 else -1,
                        "kind": "mana_sales", "thing": "", "weight": min(1.5, abs(gap) * 15),
                        "deadline": c.segment["next_sales"] + 1})
    return out


def releases(state: GameState, rng: random.Random) -> None:
    for c in state.companies.values():
        if not active(c):
            continue
        seg = c.segment
        if not seg["next_sales"]:
            seg["next_sales"] = state.week + rng.randint(1, SALES_EVERY)
        if state.week < seg["next_sales"]:
            continue
        levels = seg["levels"]
        if len(levels) < 53:
            seg["next_sales"] = state.week + SALES_EVERY
            continue
        yoy = levels[-1][1] / levels[-53][1] - 1 + rng.gauss(0, 0.01)
        prev = seg["sales"][-1][1] if seg["sales"] else None
        seg["sales"].append([state.week, yoy])
        seg["sales"] = seg["sales"][-30:]
        gap = surprise_gap(c)
        reprice(c, state.macro, lambda: shock_belief(c, SALES_LEARN * gap), immediate=0.7)
        resolve_fact(state, sales_fact(c), 1 if gap > 0 else -1)
        trend = "" if prev is None else " (last month %+.1f%%)" % (prev * 100)
        level = "households buying more than a year ago" if yoy >= 0 else "households buying less than a year ago"
        if prev is not None:
            level += ", and %s" % ("picking up" if yoy > prev else "slowing")
        better = yoy > (prev if prev is not None else 0.0)
        post(state, "event", c.ticker, "%s: %s's household sales %+.1f%% on a year ago%s - %s"
             % (SALES_SOURCE, c.name, yoy * 100, trend, level), SALES_SOURCE, 1 if better else -1)
        seg["next_sales"] = state.week + SALES_EVERY


# ---------------------------------------------------------------------------
# Household news: crazes, scares and lasting shifts
# ---------------------------------------------------------------------------
CELEBS = [
    "a celebrity archmage", "the Bard of Brightwater", "a famous dragon-tamer", "the Queen's own herbalist",
    "a wildly popular puppet-show wizard", "a retired champion jouster", "an influencer with a talking cat",
    "the most-read fortune teller in the capital", "the reigning tavern-quiz champion", "a beloved children's author",
]

CRAZES = [
    "{celeb} swears by the {product}; households queue around the block for {co}'s home mana",
    "Mana-infused tea craze sweeps the capital; {co}'s household sales jump",
    "'Glow parties' are this season's fad; shoppers strip shelves of {co}'s {product}",
    "Every home wants a {product} after {celeb} shows one off; {co} rushes stock to the shops",
    "Children's craze for floating night-lights sends families to {co}'s counters",
    "Home-enchanting fad takes off; {co}'s household mana orders soar",
    "Mana-warmed bathwater is suddenly fashionable; households snap up {co}'s {product}",
    "{celeb} hosts a 'mana-lit dinner'; next day every household wants a {product}",
    "Shoppers camp outside stores for {co}'s limited-edition {product}",
    "Singing-kettle fad: households can't get enough of {co}'s home mana",
]

SCARES = [
    "Owners report the {product} turning pets faintly blue; households hold off buying {co}'s home mana",
    "{co}'s {product} caught humming lullabies at 3am; shoppers return them in droves",
    "Billing spell double-charges {co}'s household customers; angry families cancel",
    "{co} advert promising 'infinite mana at home' ruled misleading; household sales dip",
    "Gossip that home crystals attract poltergeists spreads; households shun {co}'s {product}",
    "{co}'s mascot, Sparky the Mana Sprite, insults a duchess on stage; families boycott its home mana",
    "The {product} makes milk curdle in three districts; households switch to {rival}",
    "{co}'s home kettles found to brew everything as chamomile; shoppers lose interest",
    "{celeb} calls {co}'s {product} 'tacky'; households quietly put theirs away",
    "Households complain the {product} glows through closed eyelids; returns pile up at {co}",
    "{co}'s {product} briefly levitates a sleeping grandmother; nervous households stop buying",
]

SHIFTS_UP = [
    "Council approves mana for home heating; a lasting new market for {co}'s household sales",
    "New building code requires a mana ward in every new home, a permanent boost for {co}'s household side",
    "{rival} quits the household mana market for good; its customers move to {co}",
    "Bakers switch their home ovens to mana for good; {co} signs up households district by district",
    "Cheaper home crystal fitting cuts the cost of switching; households sign long contracts with {co}",
    "The {product} becomes a standard wedding gift; household demand for {co} settles at a higher level",
    "Council lifts its old limit on mana in homes; {co}'s household market grows permanently",
    "Insurers now discount homes with a {product}; a lasting reason for households to buy from {co}",
]

SHIFTS_DOWN = [
    "Council caps the price of household mana; {co}'s home sales squeezed for good",
    "{rival} launches cheaper home mana and wins long contracts; {co} loses household customers for good",
    "New tax on household mana passes; families cut back on {co}'s home mana for the long run",
    "Cheap enchanted firewood wins back households from {co}'s home mana for good",
    "Council bans mana in children's toys; a slice of {co}'s household sales is gone for good",
    "Households learn to recharge crystals by moonlight; {co} will sell fewer refills from now on",
    "New rule forces home crystals to be serviced yearly; the extra cost puts households off {co} for good",
]

# Light scandals on the bulk side: embarrassing, costly, survivable.
MISHAPS = [
    "{co}'s {rift} leaks glitter over a market town; cleanup bill {amt}",
    "Council inspector finds {co}'s rift safety manual written in the wrong dialect; {amt} fine",
    "{co} delivers a bulk mana shipment for the Lamplighters' Guild to the wrong city; {amt} in penalties",
    "{co} executive's enchanted carriage parked in the Council's spot for a year; {amt} fine and an apology",
    "Crews at the {rift} report the mana smelling of burnt toast; {co} spends {amt} checking the output",
    "{co} bills a city for the same month of bulk mana twice; {amt} refunded with interest",
    "{co}'s {rift} briefly turns a river purple; {amt} fine from the river council",
    "{co} caught using an unlicensed weather wizard at the {rift}; {amt} fine",
    "Guild customers complain {co}'s bulk mana arrives 'a bit fizzy'; {amt} in credits",
    "{co}'s rift gnomes win a back-pay dispute; {amt} owed",
    "Annual report printed in invisible ink by mistake; {co} pays {amt} to reprint and reassure guild buyers",
    "{co}'s rift foreman bet the {rift} logbook in a card game and lost; {amt} to win it back",
    "Council auditors find {co} measured bulk mana in 'roughly a bucket'; {amt} fine",
    "{co}'s ley line maps turn out to be upside down; {amt} spent re-surveying",
]

SERIOUS_MISHAPS = [
    "Mana surge at {co}'s {rift} cracks a city aqueduct; {amt} in repairs",
    "Ley line flare from {co}'s {rift} knocks out a city's lamps for two nights; {co} pays guilds {amt}",
    "{co} fined {amt} for drawing mana past its Council permit at the {rift}",
    "Runaway mana bubble from {co}'s {rift} floats off with a warehouse; {amt} to settle",
]


def _fill(text: str, c: Company, rng: random.Random, **extra) -> str:
    sp = spec(c)
    words = {"co": c.name, "celeb": rng.choice(CELEBS), "product": rng.choice(sp["consumer_products"]),
             "rival": rng.choice(c.rivals), "rift": rng.choice(c.products) + " rift"}
    words.update(extra)
    text = text.format(**words)
    return text[0].upper() + text[1:]


def _household_news(state: GameState, c: Company, rng: random.Random) -> str:
    kind = rng.choices(["craze", "scare", "up", "down"], weights=[3, 3, 2, 2])[0]
    seg = c.segment
    if kind in ("craze", "scare"):
        size = rng.uniform(0.06, 0.16) * (1 if kind == "craze" else -1)
        lasting = rng.random() < CRAZE_LASTS
        belief, immediate = CRAZE_BELIEF, 1.15     # the market gets carried away
        text = rng.choice(CRAZES if kind == "craze" else SCARES)
        if kind == "craze":
            seg["craze_lasting"], seg["craze_week"] = lasting, state.week
    else:
        size = rng.uniform(0.04, 0.10) * (1 if kind == "up" else -1)
        lasting = rng.random() < SHIFT_LASTS
        belief, immediate = SHIFT_BELIEF, 0.6      # ... and is slow to believe a real change
        text = rng.choice(SHIFTS_UP if kind == "up" else SHIFTS_DOWN)
    shock_truth(c, size)
    if not lasting:
        seg["fad"] += size                          # fades away over the coming weeks
    reprice(c, state.macro, lambda: shock_belief(c, belief * size), immediate=immediate)
    post(state, "event", c.ticker, _fill(text, c, rng), "Press reports", 1 if size > 0 else -1)
    return kind


def _mishap(state: GameState, c: Company, rng: random.Random) -> None:
    serious = rng.random() < 0.15
    cost = market_cap(c) * (rng.uniform(0.006, 0.015) if serious else rng.uniform(0.001, 0.004))
    text = rng.choice(SERIOUS_MISHAPS if serious else MISHAPS)
    reprice(c, state.macro, lambda: pay(c, cost), immediate=1.0)
    kick(c, state, -(0.012 if serious else 0.004))
    post(state, "event", c.ticker, _fill(text, c, rng, amt=stake(c, cost)), "Press reports", -1)


def weekly_news(state: GameState, rng: random.Random) -> None:
    for c in state.companies.values():
        if not active(c):
            continue
        if rng.random() < CONSUMER_NEWS_CHANCE:
            _household_news(state, c, rng)
        if rng.random() < MISHAP_CHANCE:
            _mishap(state, c, rng)
        seg = c.segment
        recent = state.week - seg["craze_week"] <= 6
        busy = any(s.active and s.ticker == c.ticker and s.kind in ("short_report", "craze_short")
                   for s in state.storylines)
        if recent and not busy and rng.random() < 0.08:
            start_craze_short(state, c, rng)


# ---------------------------------------------------------------------------
# Storylines of its own
# ---------------------------------------------------------------------------
PLACES = ["the old mill quarter", "three farming villages", "the harbour district", "a royal hunting forest",
          "the university town", "the river valley"]


def start_containment_breach(state: GameState, c: Company, rng: random.Random) -> Storyline:
    """Hits both sides at once: repairs and lost bulk output, and a household scare."""
    rift = rng.choice(c.products) + " rift"
    cost = market_cap(c) * rng.uniform(0.004, 0.012)
    hit = rng.uniform(0.06, 0.15)
    weeks = rng.randint(3, 8)
    scare = rng.uniform(0.04, 0.10)
    cleared = rng.random() < clamp(0.55 + (c.management.honesty - 0.65) * 0.5, 0.2, 0.85)
    s = _story(state, "containment_breach", c, state.week + rng.randint(6, 14), False,
               "Council inquiry into the %s breach (ongoing)" % rift, rift=rift, cleared=cleared, thing=rift)
    _set_fact(s, "inquiry", 1 if cleared else -1, rift)

    def breach():
        pay(c, cost)
        c.disruption_hit = hit
        c.disruption_weeks = weeks
        shock_belief(c, -0.5 * scare)
    shock_truth(c, -scare)
    c.segment["fad"] -= scare              # households come back once it blows over
    reprice(c, state.macro, breach, immediate=1.1)
    post(state, "event", c.ticker, "Containment breach at %s's %s: mana fog over %s, %s repair bill, bulk output "
         "down %d%% for about %d weeks - and households grow wary of its home crystals"
         % (c.name, rift, rng.choice(PLACES), stake(c, cost), hit * 100, weeks), "Press reports", -1, s.id)
    return s


def advance_containment_breach(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    rift = s.params["rift"]
    if s.params["cleared"]:
        kick(c, state, 0.02)
        post(state, "event", c.ticker, "Council inquiry clears %s over the %s breach; households trust its home mana again"
             % (c.name, rift), "Wizards' Council", 1, s.id)
    else:
        fine = market_cap(c) * rng.uniform(0.005, 0.015)
        lost = rng.uniform(0.03, 0.06)

        def blamed():
            pay(c, fine)
            shock_belief(c, -lost)
        shock_truth(c, -lost)
        reprice(c, state.macro, blamed, immediate=0.8)
        post(state, "event", c.ticker, "Council blames %s for the %s breach: %s fine, and households stay wary of "
             "its home mana for good" % (c.name, rift, money(fine)), "Wizards' Council", -1, s.id)
    _close(state, s)


def start_craze_short(state: GameState, c: Company, rng: random.Random) -> Storyline:
    """A short seller bets that the latest household craze will fade."""
    fades = not c.segment["craze_lasting"]
    when = c.segment["next_sales"] + SALES_EVERY + 1     # after the next two sales figures
    s = _story(state, "craze_short", c, when, False,
               "%s bet against %s's household craze (ongoing)" % (data.SHORT_SELLER, c.name), fades=fades)
    _set_fact(s, "craze", -1 if fades else 1)
    post(state, "event", c.ticker, "%s shorts %s: 'the household craze is peaking and the next sales figures will "
         "show it'" % (data.SHORT_SELLER, c.name), data.SHORT_SELLER, -1, s.id)
    kick(c, state, -0.04)
    c.short_interest += 0.06
    c.borrow_fee = borrow_fee_for(c.short_interest)
    return s


def advance_craze_short(state: GameState, s: Storyline, rng: random.Random) -> None:
    c = state.companies[s.ticker]
    if s.params["fades"]:
        kick(c, state, -0.01)
        post(state, "event", c.ticker, "%s's household craze cools, as %s predicted" % (c.name, data.SHORT_SELLER),
             "Press reports", -1, s.id)
    else:
        kick(c, state, 0.04)
        post(state, "event", c.ticker, "%s's household craze holds up; %s closes its short at a loss"
             % (c.name, data.SHORT_SELLER), "Press reports", 1, s.id)
    _close(state, s)


STARTERS["containment_breach"] = start_containment_breach
ADVANCERS["containment_breach"] = advance_containment_breach
STARTERS["craze_short"] = start_craze_short
ADVANCERS["craze_short"] = advance_craze_short
EXCLUSIVE.update({"containment_breach", "craze_short"})
