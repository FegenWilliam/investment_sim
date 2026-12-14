"""Weekly findings bulletin for companies in a ``weekly_findings`` sector
(Out of This World Enterprises).

By company policy the firm announces its 3 greatest findings every week, good
or bad, and nothing about it is hidden: the findings change its earnings power
in public and the stock reprices in the same step, before anyone can trade on
them. That is where almost all of its volatility comes from.

Balance (see tests/test_findings.py):

* about 80% yearly volatility
* average (arithmetic) return about 10% a year, but skewed: most weeks are
  small losses (expedition costs, duds), now and then a legendary find pays for
  a year of them. A typical holder over two years loses money; the lucky ones
  multiply it.
* worst possible week -33%, and only a catastrophic find (something illegal,
  cursed or dangerous to have found at all) gets near it.

Each finding is built from interchangeable parts so headlines rarely repeat.
"""
import math
import random
from typing import List, Tuple

from . import data
from .market import clamp, reprice, update_price
from .models import Company, GameState
from .news import post

SOURCE = "Weekly findings bulletin"
WORST_WEEK = math.log(0.67)      # a week can never cost more than 33%
WEEKLY_DRIFT = 0.0037            # small top-up so the average return is ~10% a year

# tier: (chance per finding, log impact low, high, label shown)
TIERS = [
    ("dud", 0.300, -0.045, -0.020, "Dud"),
    ("minor", 0.300, -0.020, 0.009, "Minor"),
    ("notable", 0.190, 0.009, 0.044, "Notable"),
    ("major", 0.090, 0.044, 0.113, "Major"),
    ("legendary", 0.022, 0.143, 0.311, "LEGENDARY"),
    ("mythic", 0.003, 0.340, 0.587, "MYTHIC"),
    ("bad", 0.091, -0.133, -0.055, "Bad"),
    ("catastrophic", 0.004, -0.400, -0.220, "CATASTROPHE"),
]


def has_findings(c: Company) -> bool:
    return bool(data.SECTORS[c.sector].get("weekly_findings"))


# ---------------------------------------------------------------------------
# Parts
# ---------------------------------------------------------------------------
ITEMS = [
    "a dragon's molar the size of a canoe", "a jar of bottled thunder", "a map to a city that moves",
    "a crown that is mildly allergic to kings", "a compass that points at regret", "a lute strung with comet hair",
    "a feather from a bird that only exists on Tuesdays", "the left boot of a giant", "a sword that hums show tunes",
    "a mirror that shows next week's weather", "a phoenix egg (still warm)", "a teapot that refills with starlight",
    "a staircase that goes sideways", "an hourglass running backwards", "a coin with three sides",
    "a chessboard where the pieces cheat", "a quill that writes in its owner's voice", "a candle that burns cold",
    "a lantern holding a captive sunset", "a cloak woven from fog", "a golem's spare heart",
    "a ship in a bottle that is the real ship", "a cartographer's map of the inside of a dream",
    "a basilisk's monocle", "a unicorn's tax records", "a bell that rings in the past",
    "a chest of fairy gold (counted twice)", "a door with nothing behind it, from both sides",
    "a bag of seeds that grow into staircases", "a kraken's signet ring", "a stone that remembers being a mountain",
    "a book that reads its reader", "a violin carved from a lightning-struck oak", "a bottle of liquid moonlight",
    "a wizard's unpaid library fines, enchanted", "a throne made of petrified laughter", "a spoon that stirs time",
    "a goblet that only fills for liars", "a set of wind chimes tuned to earthquakes", "a mermaid's comb of black pearl",
    "a gauntlet that remembers every handshake", "a music box playing a song no one has written yet",
    "a pocket watch that is a few minutes wise", "a sapphire with a small storm inside", "a scroll of unfinished spells",
    "a helmet that thinks for you (badly)", "an anchor from a ship that sailed the sky", "a mask of the old sun",
    "a griffin saddle, lightly used", "a harp that plays itself when sad", "a ring that makes you slightly taller",
    "a glacier's heart, kept frozen", "a box of bottled echoes", "a jester's bell that is still laughing",
    "a sentient umbrella", "a beehive that produces liquid gold", "a pair of seven-league slippers",
    "a ledger of every deal ever made with a crossroads demon", "a tapestry that updates itself",
    "an oracle's out-of-office message", "a lamp, still occupied", "a fossilised wish",
]

LEGENDARY_ITEMS = [
    "the Crown of the Drowned Kings", "a living star the size of a peach", "the last breath of the first dragon",
    "the Key to the Library at the End of the World", "the original recipe for gravity",
    "a seed of the World Tree", "the Mirror of Ninefold Truth", "the Bell that Woke the Mountains",
    "the Ledger of the Gods, with interest", "the Lantern of the Lost Sun", "a feather from the Phoenix Queen",
    "the Throne of the Sky Emperors", "the Chalice of Endless Wine", "a shard of the Moon's first face",
    "the Sword that Cut the Sea in Two", "the Atlas of Unmapped Heavens", "a perfectly intact sphinx riddle (unanswered)",
    "the Harp of the Wind Lords", "the Seventh Philosopher's Stone (the first six were fakes)",
    "the Egg of the Leviathan", "the Compass of the Wandering Isles", "the Crown Jewels of a kingdom that never existed",
]

MYTHIC_ITEMS = [
    "the actual Sun's spare key", "the source code of luck", "a door to a second, cheaper universe",
    "the Heart of the Void, sealed and stable", "the Throne of Time itself", "the first word ever spoken",
    "a fully working wish factory", "the deed to the Moon", "the Godforge, still hot",
    "the instruction manual for the stars",
]

CATASTROPHIC_ITEMS = [
    "a sealed god", "the Plague Choir's songbook", "a crown that eats kingdoms", "a bottled apocalypse (cork loose)",
    "the Hollow King's unburied heart", "an egg that hatches eclipses", "a book that writes laws into reality",
    "a mirror holding a second, angrier sun", "the Void Seed", "the Shroud of the Unnamed",
]

PLACES = [
    "a frozen sea", "the lungs of a dead god", "a volcano's attic", "the bottom of a wishing well",
    "a sunken cathedral", "the back of a sleeping turtle-island", "a library under the desert",
    "a crack in the sky over the northern wastes", "a goblin pawnshop", "a lighthouse on the edge of the map",
    "the vaults of a bankrupt sky-baron", "a cave that breathes", "a forest where it is always 4pm",
    "the bed of a dried-up river of mercury", "a lich's estate sale", "an abandoned clockwork city",
    "a reef made of swords", "the stomach of a stone whale", "a tower that grows downward",
    "a market that only exists during eclipses", "the ruins of the Glass Empire", "a fairy ring at low tide",
    "the hoard of a retired dragon", "an iceberg shaped like a cathedral", "a tomb with a gift shop",
    "a bog that remembers everything", "the dark side of a floating island", "a salt mine on the Moon's reflection",
    "a sphinx's lost-and-found", "a smuggler's bunker in the cloud sea", "the attic of a haunted observatory",
]

CONDITIONS = [
    "", "", "", " (slightly on fire)", " (humming)", " (cursed, mildly)", " (still glowing)",
    " (in mint condition)", " (missing one gem)", " (occasionally screams)", " (very sticky)",
    " (warm to the touch)", " (smells of thunder)", " (signed by its maker)", " (slightly haunted)",
    " (in a box marked DO NOT)", " (with original packaging)", " (whispering)", " (upside down, permanently)",
]

BUYERS = [
    "a guild of sky-merchants", "an anonymous collector in the cloud cities", "the Archmage's Consortium",
    "a dragon with a diversified portfolio", "the Royal Museum of Improbable Things", "a sovereign wealth fund",
    "three rival duchies (jointly, reluctantly)", "a reclusive billionaire with a moat", "the Dwarven Mining Bank",
    "an elven art cooperative", "a very rich ghost", "a sultanate of the eastern dunes", "the Alchemists' Union",
    "a pension fund that should know better", "a tech founder who wants to live forever",
    "the Society of Gentleman Necromancers", "a vampire family office", "an orbital monastery",
    "a celebrity sorcerer", "the Bank of the Seven Seas", "a collector who pays only in gemstones",
]

DUD_REVEALS = [
    "turns out to be a very old sandwich", "is a convincing replica made by a bored apprentice",
    "is real but nobody wants it", "crumbles to dust in the appraisal room",
    "is authentic, unremarkable, and expensive to store", "already belongs to a museum that wants it back",
    "is just a regular rock, appraisers confirm sadly", "works, but only for its original owner (deceased)",
    "is the third identical one this year; prices collapse", "was cheaper to leave where it was",
    "is magical in a way that nobody can monetise", "fails authentication by a narrow margin",
    "needs a permit costing more than it is worth", "is real, but the expedition to get it cost a fortune",
    "is delightful and worthless", "is claimed by a ghost; settlement pending", "is sold at a loss to clear the vault",
]

MINOR_OUTCOMES = [
    "sold to {buyer} for a modest sum", "goes to auction and barely covers the trip",
    "sold to {buyer} after polite haggling", "leased to a travelling museum",
    "fetches a fair price from {buyer}", "sold at a small profit", "kept in the vault for now; appraised fairly",
]

NOTABLE_OUTCOMES = [
    "{buyer} pays handsomely", "sold to {buyer} above estimate", "a quiet bidding war, won by {buyer}",
    "{buyer} pays in rubies", "auctioned to a packed room", "commissioned replicas sell out in hours",
    "licensed to {buyer} for a decade",
]

MAJOR_OUTCOMES = [
    "bidding war between {buyer} and {buyer2}", "{buyer} pays a record sum", "auction stopped twice for fainting",
    "sold to {buyer} in an all-gem deal", "{buyer} outbids three kingdoms", "museums form a queue around the block",
    "the appraiser retires on the spot",
]

LEGENDARY_OUTCOMES = [
    "{buyer} and {buyer2} bid it to a sum that has its own name", "markets in five realms halt trading",
    "the auction runs for three days and nights", "kingdoms take out loans to bid",
    "appraisers weep openly", "{buyer} pays enough to buy a small country (and does)",
]

BAD_OUTCOMES = [
    "exposed as a forgery after sale; refunds issued", "expedition crew lost; families compensated",
    "the item escapes the vault", "cursed: the whole warehouse must be exorcised",
    "seized at the border pending an inquiry", "the buyer backs out and sues",
    "turns out to be stolen from {buyer}; returned with damages", "explodes during appraisal",
    "the expedition ship is lost to a kraken, with most of its cargo", "wakes up and leaves, with the vault keys",
    "turns the appraisal team into very valuable statues (lawsuit filed)",
    "dissolves on contact with sunlight, along with the insurance",
]

CATASTROPHIC_OUTCOMES = [
    "illegal to even possess under the Treaty of Seven Crowns; regulators raid the vaults",
    "awakens; three cities file suit and the company's licences are suspended",
    "the High Court rules that finding it was itself a crime; massive fines",
    "a whole province is evacuated; the company is liable for every cottage",
    "two kingdoms declare the company an enemy of the realm; assets frozen",
    "the Mages' Tribunal opens a criminal case against the expedition and its funders",
    "its curse spreads to the company's own vaults; half the inventory is lost",
    "insurers refuse to cover anything the company owns until it is destroyed (at great cost)",
]

VERDICTS = [
    (0.20, "A WEEK FOR THE HISTORY BOOKS"), (0.10, "LEGENDARY WEEK"), (0.05, "A great week in the vaults"),
    (0.015, "A good week"), (-0.015, "A middling week"), (-0.05, "An underwhelming week, and we will not hide it"),
    (-0.15, "A bad week"), (-1.0, "A DISASTROUS WEEK"),
]


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------
def _tier(rng: random.Random) -> Tuple[str, float, str]:
    x = rng.random()
    acc = 0.0
    for name, p, lo, hi, label in TIERS:
        acc += p
        if x < acc:
            return name, rng.uniform(lo, hi), label
    name, _, lo, hi, label = TIERS[1]
    return name, rng.uniform(lo, hi), label


def _buyers(rng: random.Random) -> Tuple[str, str]:
    a, b = rng.sample(BUYERS, 2)
    return a, b


def _describe(kind: str, rng: random.Random) -> str:
    place = rng.choice(PLACES)
    buyer, buyer2 = _buyers(rng)
    if kind == "mythic":
        item = rng.choice(MYTHIC_ITEMS)
        outcome = rng.choice(LEGENDARY_OUTCOMES)
        text = "%s, from %s: %s" % (item[0].upper() + item[1:], place, outcome)
    elif kind == "legendary":
        item = rng.choice(LEGENDARY_ITEMS)
        outcome = rng.choice(LEGENDARY_OUTCOMES)
        text = "%s, from %s: %s" % (item[0].upper() + item[1:], place, outcome)
    elif kind == "catastrophic":
        item = rng.choice(CATASTROPHIC_ITEMS)
        outcome = rng.choice(CATASTROPHIC_OUTCOMES)
        text = "%s, dug out of %s: %s" % (item[0].upper() + item[1:], place, outcome)
    else:
        item = rng.choice(ITEMS)
        if "(" not in item:
            item += rng.choice(CONDITIONS)
        pool = {"dud": DUD_REVEALS, "minor": MINOR_OUTCOMES, "notable": NOTABLE_OUTCOMES,
                "major": MAJOR_OUTCOMES, "bad": BAD_OUTCOMES}[kind]
        outcome = rng.choice(pool)
        text = "%s from %s %s" % (item[0].upper() + item[1:], place,
                                  outcome if kind == "dud" else "- " + outcome)
    return text.format(buyer=buyer, buyer2=buyer2)


def draw_week(rng: random.Random) -> Tuple[List[Tuple[str, float, str]], float]:
    """Three findings (kind, log impact, text) ranked biggest first, and the
    week's total log impact on the company's earnings power."""
    finds = []
    for _ in range(3):
        kind, impact, label = _tier(rng)
        finds.append((kind, impact, "[%s] %s" % (label, _describe(kind, rng))))
    finds.sort(key=lambda f: -abs(f[1]))
    total = max(WORST_WEEK, sum(f[1] for f in finds) + WEEKLY_DRIFT)
    return finds, total


def _verdict(move: float) -> str:
    for threshold, text in VERDICTS:
        if move >= threshold:
            return text
    return VERDICTS[-1][1]


def weekly_bulletin(state: GameState, rng: random.Random) -> None:
    """Announce this week's 3 greatest findings and reprice at once."""
    for c in state.companies.values():
        if not has_findings(c):
            continue
        finds, total = draw_week(rng)

        def apply():
            c.perceived_core_eps = max(0.05, c.perceived_core_eps * math.exp(total))
            c.core_eps = c.perceived_core_eps
        before = c.price
        reprice(c, state.macro, apply, immediate=1.0)
        move = c.price / before - 1.0
        post(state, "findings", c.ticker, "%s weekly findings: %s - stock %+.1f%%"
             % (c.name, _verdict(math.log(1 + move)), move * 100), SOURCE, 1 if move > 0 else -1, ref=0)
        for i, (kind, impact, text) in enumerate(finds, 1):
            post(state, "findings", c.ticker, "#%d %s (%+.1f%%)" % (i, text, (math.exp(impact) - 1) * 100),
                 SOURCE, 1 if impact > 0 else -1, ref=i)


def enforce_worst_week(c: Company, macro, week_start_price: float) -> None:
    """Whatever else moved it this week (rates, trades, rumors), a findings stock
    never ends a week more than 33% below where it started."""
    if not has_findings(c):
        return
    floor = math.exp(WORST_WEEK) * week_start_price
    if c.price < floor:
        c.sentiment = clamp(c.sentiment + math.log(floor / c.price) + 1e-6, -1.2, 1.2)
        update_price(c, macro)


def bulletin_lines(items) -> List[Tuple[str, List[str]]]:
    """Group findings news into (verdict, [finds]) per company-week, in order."""
    out = []
    for n in items:
        if n.kind != "findings":
            continue
        if n.ref == 0 or not out:
            out.append((n.headline, []))
        else:
            out[-1][1].append(n.headline)
    return out
