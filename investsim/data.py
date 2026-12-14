"""Static game data: sectors, companies, names and flavour text.

Everything here is public knowledge in the game except the fields marked HIDDEN,
which seed the companies' true (secret) fundamentals at the start of a game.
"""

# ---------------------------------------------------------------------------
# Sectors
# ---------------------------------------------------------------------------
# cyclicality/cycle_score are public (shown in the company screen): how strongly
# the sector's earnings follow the economy. oil/rates sensitivity is described in the blurb.
SECTORS = {
    "Software": {
        "cycle_score": 3,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Moderately cyclical",
        "blurb": "High margins and growth; valuations are sensitive to interest rates.",
        "storylines": {"lawsuit": 3, "product_launch": 4, "regulatory_probe": 2, "contract": 3,
                       "cyber_breach": 3, "ceo_departure": 1, "short_report": 1, "activist": 1},
    },
    "Semiconductors": {
        "cycle_score": 5,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Highly cyclical",
        "blurb": "Boom-and-bust demand cycles; exposed to supply chain shocks.",
        "storylines": {"lawsuit": 3, "product_launch": 4, "contract": 3, "supply_disruption": 2,
                       "recall": 1, "ceo_departure": 1, "short_report": 1, "activist": 1},
    },
    "Pharmaceuticals": {
        "cycle_score": 1,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Defensive",
        "blurb": "Earnings barely care about the economy; drug trials make or break the stock.",
        "storylines": {"clinical_trial": 6, "lawsuit": 3, "regulatory_probe": 2, "recall": 2,
                       "ceo_departure": 1, "short_report": 1, "activist": 1},
    },
    "Energy": {
        "cycle_score": 3,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Cyclical, tied to oil prices",
        "blurb": "Profits rise and fall with the oil price.",
        "storylines": {"discovery": 5, "lawsuit": 2, "regulatory_probe": 2, "strike": 2, "contract": 2,
                       "ceo_departure": 1, "short_report": 1, "activist": 1},
    },
    "Automotive": {
        "cycle_score": 5,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Highly cyclical",
        "blurb": "Big-ticket purchases that people delay in bad times; hurt by high fuel prices.",
        "storylines": {"product_launch": 4, "recall": 4, "strike": 3, "supply_disruption": 2, "lawsuit": 2,
                       "ceo_departure": 1, "short_report": 1, "activist": 1},
    },
    "Consumer Electronics": {
        "cycle_score": 4,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Cyclical",
        "blurb": "Product cycles drive results; hit-or-miss launches.",
        "storylines": {"product_launch": 5, "recall": 2, "supply_disruption": 2, "lawsuit": 2, "cyber_breach": 1,
                       "ceo_departure": 1, "short_report": 1, "activist": 1},
    },
    "Banking": {
        "cycle_score": 4,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Cyclical; earns more when interest rates are high",
        "blurb": "Loan losses rise in recessions; higher rates widen lending margins.",
        "storylines": {"lawsuit": 3, "regulatory_probe": 4, "cyber_breach": 3, "contract": 1,
                       "ceo_departure": 1, "short_report": 1, "activist": 1},
    },
    "Retail": {
        "cycle_score": 3,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Mildly cyclical",
        "blurb": "Thin margins; sensitive to consumer spending and supply chains.",
        "storylines": {"product_launch": 2, "recall": 2, "strike": 2, "supply_disruption": 2, "cyber_breach": 2,
                       "lawsuit": 2, "ceo_departure": 1, "short_report": 1, "activist": 2},
    },
    "Utilities": {
        "cycle_score": 1,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Defensive; behaves like a bond",
        "blurb": "Steady regulated profits and big dividends; falls when interest rates rise.",
        "storylines": {"regulatory_probe": 4, "lawsuit": 3, "contract": 2, "strike": 1,
                       "ceo_departure": 1, "activist": 1},
    },
    "Industrials": {
        "cycle_score": 4,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Cyclical",
        "blurb": "Machinery and infrastructure; big contracts are lumpy.",
        "storylines": {"contract": 5, "strike": 2, "supply_disruption": 2, "recall": 1, "lawsuit": 2,
                       "product_launch": 1, "ceo_departure": 1, "short_report": 1, "activist": 1},
    },
    # Fantasy sector: a split-demand company (investsim/segments.py). Bulk sales to
    # guilds and cities follow the economy and oil; household sales hold up in bad times.
    "Mana Extraction": {
        "cycle_score": 3,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Split: bulk sales follow the economy and oil; household sales hold up in bad times",
        "blurb": ("Two businesses in one: bulk mana sold to guilds, cities and the Council (like an energy "
                  "company, tied to the economy and oil) and mana sold straight to households (steady, but "
                  "prone to crazes and scares). Which half is bigger shifts over time, and decides how the "
                  "stock behaves. Monthly Household Mana Sales figures track the household side."),
        "storylines": {"discovery": 5, "contract": 2, "strike": 2, "regulatory_probe": 2, "lawsuit": 2,
                       "recall": 2, "product_launch": 2, "containment_breach": 2, "supply_disruption": 1,
                       "ceo_departure": 1, "short_report": 1, "activist": 1},
    },
    # Fantasy sector. Its news comes only from the weekly findings bulletin
    # (investsim/findings.py): no storylines, no corporate actions, no hidden truth.
    "Rare Fantasy Goods": {
        "cycle_score": 1,   # public: 1 = defensive ... 5 = highly cyclical
        "cyclicality": "Counter-cyclical: the ultra-rich buy relics in any economy",
        "blurb": ("Lives and dies by what its expeditions dig up. By company policy it announces its 3 greatest "
                  "findings every week, good or bad, and the stock reprices at once. Extremely volatile; "
                  "nothing about it is hidden."),
        "storylines": {},
        "weekly_findings": True,
    },
}

# ---------------------------------------------------------------------------
# Companies
# ---------------------------------------------------------------------------
# Public: ticker, name, sector, description, price, shares, liquidity, dividend.
# HIDDEN (randomised a little each game): base_growth, eps_vol, quality.
# Sensitivities (econ_beta, oil_beta, rate_beta, market_beta) are implied by
# the public sector description but the exact numbers are not shown.
COMPANIES = [
    dict(ticker="TECH", name="TechCorp", sector="Software",
         description="Enterprise cloud software and AI tools.",
         price=150.0, shares=2.6e9, liquidity="HIGH",
         base_growth=0.11, econ_beta=0.7, oil_beta=0.0, rate_beta=0.0, market_beta=1.15,
         idio_vol=0.013, eps_vol=0.007, risk=0.010, cash_frac=0.08, debt_frac=0.02, payout=0.15,
         products=["CloudNine Suite", "Nimbus AI Assistant", "DataForge Platform", "TechCorp Workspace 12"],
         rivals=["Orion Systems", "Quantra Labs", "BlueShift Software"]),
    dict(ticker="CHIP", name="NovaChip", sector="Semiconductors",
         description="Designs processors for data centers and phones.",
         price=88.0, shares=2.1e9, liquidity="HIGH",
         base_growth=0.10, econ_beta=1.7, oil_beta=0.0, rate_beta=0.0, market_beta=1.35,
         idio_vol=0.016, eps_vol=0.011, risk=0.018, cash_frac=0.06, debt_frac=0.05, payout=0.10,
         products=["Vega X9 processor", "Helix 3nm chip", "NovaLink AI accelerator", "Pulsar mobile chipset"],
         rivals=["Tessera Micro", "Krypton Semiconductor", "Arclight Devices"]),
    dict(ticker="PHRM", name="PharmaCare", sector="Pharmaceuticals",
         description="Develops drugs for heart disease, cancer and diabetes.",
         price=220.0, shares=1.1e9, liquidity="MEDIUM",
         base_growth=0.05, econ_beta=0.2, oil_beta=0.0, rate_beta=0.0, market_beta=0.7,
         idio_vol=0.011, eps_vol=0.004, risk=0.008, cash_frac=0.06, debt_frac=0.10, payout=0.45,
         products=["Velorex", "Cardiomab", "Nexapril", "Oncivar", "Glucentra"],
         rivals=["Meridian Biologics", "Halcyon Therapeutics", "Corvane Pharma"]),
    dict(ticker="ENRG", name="EnergyPlus", sector="Energy",
         description="Oil and natural gas producer with refineries.",
         price=110.0, shares=1.8e9, liquidity="MEDIUM",
         base_growth=0.02, econ_beta=0.8, oil_beta=0.8, rate_beta=0.0, market_beta=0.9,
         idio_vol=0.013, eps_vol=0.007, risk=0.015, cash_frac=0.04, debt_frac=0.15, payout=0.50,
         products=["Kestrel Basin", "North Varga field", "Sable Ridge shale", "Coral Deep offshore block"],
         rivals=["Petrona Holdings", "Ridgeline Oil", "Westmark Energy"]),
    dict(ticker="AUTO", name="AutoDrive", sector="Automotive",
         description="Mass-market cars, trucks and electric vehicles.",
         price=95.0, shares=1.7e9, liquidity="MEDIUM",
         base_growth=0.04, econ_beta=1.6, oil_beta=-0.35, rate_beta=0.0, market_beta=1.25,
         idio_vol=0.015, eps_vol=0.010, risk=0.020, cash_frac=0.06, debt_frac=0.20, payout=0.25,
         products=["Volta EV sedan", "Ranger X pickup", "Comet compact SUV", "AutoPilot 4 software"],
         rivals=["Kessler Motors", "Yamato Auto", "Freeway Group"]),
    dict(ticker="ELEC", name="ElectroMax", sector="Consumer Electronics",
         description="Phones, laptops, TVs and smart-home devices.",
         price=85.0, shares=1.8e9, liquidity="MEDIUM",
         base_growth=0.06, econ_beta=1.1, oil_beta=0.0, rate_beta=0.0, market_beta=1.1,
         idio_vol=0.014, eps_vol=0.008, risk=0.012, cash_frac=0.10, debt_frac=0.05, payout=0.20,
         products=["Max Phone 15", "AirBook laptop", "LumaView OLED TV", "HomeHub speaker"],
         rivals=["Sorai Electronics", "Pixelon", "Brightwave"]),
    dict(ticker="BANK", name="Summit Bank", sector="Banking",
         description="Large national bank: loans, cards and investment banking.",
         price=62.0, shares=3.0e9, liquidity="HIGH",
         base_growth=0.04, econ_beta=1.3, oil_beta=0.0, rate_beta=0.05, market_beta=1.15,
         idio_vol=0.011, eps_vol=0.006, risk=0.015, cash_frac=0.04, debt_frac=0.0, payout=0.35,
         products=["Summit Rewards card", "SummitDirect app", "Summit Wealth"],
         rivals=["Harbor National", "Crown Trust", "First Meridian"]),
    dict(ticker="SHOP", name="HomeHarbor", sector="Retail",
         description="Big-box stores for groceries, home goods and clothing.",
         price=72.0, shares=1.5e9, liquidity="MEDIUM",
         base_growth=0.035, econ_beta=0.7, oil_beta=-0.10, rate_beta=0.0, market_beta=0.85,
         idio_vol=0.011, eps_vol=0.006, risk=0.012, cash_frac=0.05, debt_frac=0.12, payout=0.35,
         products=["HomeHarbor Express", "Harbor+ membership", "HarborFresh grocery delivery"],
         rivals=["ValuMart", "Crestline Stores", "Penny Lane"]),
    dict(ticker="GRID", name="GridLine Utilities", sector="Utilities",
         description="Regulated electricity and gas supplier for 12 million homes.",
         price=48.0, shares=2.2e9, liquidity="MEDIUM",
         base_growth=0.025, econ_beta=0.15, oil_beta=0.0, rate_beta=-0.025, market_beta=0.5,
         idio_vol=0.008, eps_vol=0.003, risk=0.004, cash_frac=0.02, debt_frac=0.40, payout=0.70,
         products=["Westvale wind farm", "Coastline grid upgrade", "SmartMeter program"],
         rivals=["Northern Power", "Clearwater Energy"]),
    dict(ticker="INDU", name="Ironclad Industries", sector="Industrials",
         description="Construction equipment, rail systems and factory automation.",
         price=130.0, shares=0.9e9, liquidity="MEDIUM",
         base_growth=0.045, econ_beta=1.3, oil_beta=-0.10, rate_beta=0.0, market_beta=1.1,
         idio_vol=0.013, eps_vol=0.007, risk=0.012, cash_frac=0.05, debt_frac=0.15, payout=0.30,
         products=["Titan excavator", "RailMax signalling", "AutoFab robotics line"],
         rivals=["Steelbridge Corp", "Hanover Machines", "Vantage Heavy Industries"]),
    # Fantasy: a split-demand company (segments.py). The betas and risk below are only
    # starting values: every week they are blended from SEGMENTS by its public mix.
    dict(ticker="BLUE", name="Blue Energy Industries", sector="Mana Extraction",
         description="Pulls mana from rifts; sells it in bulk to guilds and cities, and direct to households.",
         price=100.0, shares=1.2e9, liquidity="MEDIUM",
         base_growth=0.03, econ_beta=0.66, oil_beta=0.39, rate_beta=0.0, market_beta=0.82,
         idio_vol=0.015, eps_vol=0.005, risk=0.012, cash_frac=0.04, debt_frac=0.15, payout=0.32,
         products=["Glimmerdeep", "Azure Fen", "Stormcrown", "Hollowmere"],     # its rifts
         rivals=["Arcanum Power", "Ley & Sons", "Starwell Collective"]),
    # Fantasy: all the volatility comes from the weekly findings bulletin (findings.py),
    # which moves its earnings power in public. Almost no mood (idio_vol, market_beta),
    # no growth of its own (every penny goes back into expeditions), no dividend.
    dict(ticker="OOTW", name="Out of This World Enterprises", sector="Rare Fantasy Goods",
         description="Expeditions to impossible places; sells what it finds to collectors, guilds and governments.",
         price=500.0, shares=70e6, liquidity="VERY_LOW",
         base_growth=0.0, econ_beta=-0.3, oil_beta=0.0, rate_beta=0.0, market_beta=0.1,
         idio_vol=0.003, eps_vol=0.0, risk=0.03, cash_frac=0.0, debt_frac=0.0, payout=0.0,
         products=["deep-vault expeditions", "relic auctions", "collector appraisals"],
         rivals=["Beyond Reach Holdings", "The Gilded Spade Company"]),
]

# Split-demand companies (segments.py). ``share`` = household side's share of
# operating profits at the start. Each side has its own sensitivities; the company
# uses a blend weighted by its public mix, so a household-heavy company behaves
# (and is valued) more like a defensive stock.
SEGMENTS = {
    "BLUE": {
        "share": 0.40,
        "consumer_name": "household mana", "wholesale_name": "bulk mana",
        "wholesale": {"econ_beta": 1.0, "oil_beta": 0.55, "market_beta": 1.0, "risk": 0.016},
        "consumer": {"econ_beta": 0.15, "oil_beta": 0.15, "market_beta": 0.55, "risk": 0.006},
        "consumer_products": ["Blue Hearth home crystal", "WardWell door wards", "ManaMatic kettle",
                              "Glowpaper lamp refills", "Blue+ mana subscription"],
    },
}

LIQUIDITY = {
    # half bid-ask spread, share of market cap traded per week
    "HIGH": {"half_spread": 0.0005, "weekly_turnover": 0.04, "label": "High"},
    "MEDIUM": {"half_spread": 0.0010, "weekly_turnover": 0.025, "label": "Medium"},
    "LOW": {"half_spread": 0.0025, "weekly_turnover": 0.012, "label": "Low"},
    "VERY_LOW": {"half_spread": 0.006, "weekly_turnover": 0.006, "label": "Very low"},
}

# ---------------------------------------------------------------------------
# Management
# ---------------------------------------------------------------------------
# The style is public (CEOs build reputations); competence and honesty are hidden.
MANAGEMENT_STYLES = {
    "disciplined": "Disciplined: buys back stock when it is cheap, rarely overpays for deals.",
    "empire_builder": "Empire builder: loves big acquisitions, sometimes overpays.",
    "shareholder_friendly": "Shareholder-friendly: generous dividends and steady buybacks.",
    "visionary": "Visionary: spends heavily on new products; guidance tends to be optimistic.",
    "cautious": "Cautious: hoards cash and gives conservative guidance.",
}

FIRST_NAMES = ["Dana", "Marcus", "Priya", "Elena", "Tomas", "Grace", "Hiro", "Amara", "Victor", "Lena",
               "Rafael", "Sofia", "Owen", "Mei", "Jonah", "Ingrid", "Kofi", "Nadia", "Samuel", "Yara",
               "Felix", "Hannah", "Arjun", "Clara", "Mateo", "Zoe", "Elliot", "Rosa"]
LAST_NAMES = ["Reyes", "Lindqvist", "Okafor", "Chen", "Hartmann", "Novak", "Sato", "Mbeki", "Duarte",
              "Kowalski", "Brennan", "Ferreira", "Ito", "Adeyemi", "Moreau", "Castillo", "Varga",
              "Holt", "Nakamura", "Ivanova", "Whitfield", "Sandoval", "Quinn", "Abernathy"]

# ---------------------------------------------------------------------------
# News sources (all fictional)
# ---------------------------------------------------------------------------
# HIDDEN: leak_rate, accuracy, fabrication. Players only see the description
# and the track record the game measures as rumors resolve.
OUTLETS = {
    "The Ledger": {
        "description": "Old-school financial paper. Rarely runs rumors, careful sourcing.",
        "leak_rate": 0.10, "accuracy": 0.86, "fabrication": 0.04, "style": "measured",
    },
    "MarketPulse": {
        "description": "Fast-moving markets news site. Often first, sometimes wrong.",
        "leak_rate": 0.20, "accuracy": 0.68, "fabrication": 0.25, "style": "brisk",
    },
    "StreetBuzz": {
        "description": "Gossip blog and trading forum aggregator. Loud, early, unreliable.",
        "leak_rate": 0.32, "accuracy": 0.55, "fabrication": 0.80, "style": "hype",
    },
}

# HIDDEN: skill = how much of the company's true outlook the firm can see.
ANALYST_FIRMS = {
    "Halvorsen & Pike": {"skill": 0.60, "herding": 0.15,
                         "description": "Boutique research shop known for deep company work."},
    "Crestmark Securities": {"skill": 0.35, "herding": 0.30,
                             "description": "Big brokerage research desk."},
    "Bluefin Partners": {"skill": 0.12, "herding": 0.55, "momentum": 0.6,
                         "description": "Momentum-minded sell-side firm."},
}

SHORT_SELLER = "Graywater Research"
CENTRAL_BANK = "the Central Bank"
OIL_CARTEL = "the Petroleum Exporters Council"
