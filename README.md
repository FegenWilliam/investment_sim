# Investment Simulator

A turn-based stock market game for the terminal. You start with $100,000 and
try to beat the market and four AI hedge funds over a set number of weeks.

```bash
python3 investment_sim.py
```

Needs Python 3.6 or newer and nothing else (on 3.6, `pip install -r requirements.txt`
for the `dataclasses` backport).

## How the market works

Each company has a hidden truth (real earnings power, growth, how good and how
honest its management is) and a public belief about it. The price is what the
public belief is worth, discounted at interest rates plus a risk premium, times
a mood factor (sentiment) that fades over time.

Prices move when the public learns something:

- **Earnings** every 13 weeks. Results are compared to analyst expectations, and
  management gives guidance (which some managements shade).
- **Storylines** — lawsuits, drug trials, product launches, recalls, regulatory
  probes, strikes, contracts, cyber breaches, activist investors, short-seller
  reports, CEO departures. Each runs over several weeks with its own stages, and
  the dollar numbers in the headlines are the real effects.
- **Company decisions** — buybacks, acquisitions, share issues, cost cuts,
  expansions, dividends. What a company does depends on its management style
  and its finances.
- **The economy** — a hidden business cycle, GDP and inflation releases, a
  business survey (PMI) that leads GDP, central bank meetings and oil shocks.
  Cyclical sectors react more.
- **Rumors** from three news outlets that leak real stories with different
  reliability. Their track records are public. A rumor about a dated event is
  judged on that date; any other rumor that hasn't come true within 20 weeks
  counts as wrong. Every rumor shows the week it will be judged by.
- **Analysts** from three firms of differing skill, also graded publicly, and
  **insider filings** (discretionary trades mean something; planned sales don't).

The market under-reacts to some news and over-reacts to other news, so there is
an edge to be found — but no guaranteed one.

## Fantasy: Blue Energy Industries (BLUE)

The split company: two businesses in one stock, at $100.

- **Bulk mana** (about 60% of profit at the start) is sold to guilds, cities and
  the Council. It behaves like an energy company: it follows the economy and oil,
  and has the usual storylines (rift surveys, contracts, strikes, probes).
- **Household mana** (about 40%) is sold straight to homes. It is defensive
  (households keep their hearths lit in a recession) but prone to crazes and scares.
- The split moves with the news, and every set of results shows it. A run of
  lasting household demand can make household the bigger half (about 1 game in 6).
  The stock then swings less and is valued more like a defensive stock.
- So there are two kinds of news, and the skill is telling which half a headline
  hits and whether it will last. Crazes and scares are big but mostly temporary,
  and the market tends to get carried away. Lasting shifts (new rules, a rival
  leaving, a price cap) are smaller, and the market is slow to price them. Some
  crazes do stick. A containment breach hits both halves at once.
- **Household Mana Sales** come out every 4 weeks: an early, noisy read of the
  household half, like the business survey for the economy.
- Its scandals are mostly embarrassing rather than grave: glitter leaks, a mascot
  insulting a duchess, pets turned faintly blue. They cost small fines and bills.
- A bit more volatile than EnergyPlus (about 26% a year vs 24%). Analysts cover it,
  medium liquidity, a dividend of about 2.5%.

The split and its news live in `investsim/segments.py`.

## Fantasy: Out of This World Enterprises (OOTW)

The lottery ticket of the board.

- By company policy it announces its **3 greatest findings every week**, good or
  bad: dragon molars, bottled thunder, the deed to the Moon, or a sealed god that
  is illegal to have found at all. The stock reprices at once, in the same step,
  so nobody can trade on a bulletin before the price moves.
- About **80% yearly volatility** (every other stock is 20–32%), with almost no
  mood swings: the findings are nearly all of it.
- Fair on average (about 10% a year) but skewed: most weeks are small losses,
  and rare legendary finds pay for them. Over a 2-year game it ends below its
  $500 start about 2 games in 3, loses 75%+ about 1 game in 5, and more than
  doubles about 1 game in 6.
- Worst possible week: **−33%**, reached only by catastrophic finds (cursed,
  dangerous or illegal to have found).
- Nothing is hidden, so rumors, insiders and analysts tell you nothing (no analyst
  covers it). Very low liquidity makes trading in and out expensive.
- Mildly counter-cyclical and barely tied to the market. The AI funds hold at
  most about 5% of their money in it.

The findings and their balance live in `investsim/findings.py`.

## Fantasy: Quantum Singularity

A permanent coin flip on your cash (menu 16, or `quantum buy N` for a chatbot).

- $1,000 a unit, paid with cash (no margin). It can **never be sold** and is **not
  counted in net worth**, so every unit costs you $1,000 of net worth for good.
- Every week a coin is flipped: heads it **gives** you cash, tails it **eats** cash,
  the current rate x $1,000 per unit. It happens after interest and before the margin
  check.
- Both rates start at 2%. Each time a side fires, that side's rate rises by a random
  0.2–0.5%, up to 10%. The rates belong to the player, so new units use the current ones.
- On average the gives and eats roughly cancel; what it does is swing your cash. A give
  can rescue you from a margin call; an eat can put you on margin, margin-call you or
  bankrupt you. The AI funds never buy it.

It lives in `investsim/quantum.py`.

## Accounts

- Buy, sell, short and cover any company; buy an index fund; park cash in T-bills.
- T-bills pay the policy rate and must be paid for in full with cash: no margin.
- Margin: you may borrow up to 2x your equity (interest = policy rate + 2.5%).
  Below 25% equity you are margin-called; at zero you are bankrupt.
- Trades pay a bid/ask spread plus price impact that grows with size.
- Shorts pay a borrow fee that follows short interest: it climbs when a stock is
  falling, under a short-seller attack, or shorted by players and funds in the game.

## AI funds

Granite Value Partners (value), Velocity Capital (earnings momentum), Catalyst
Event Fund (news and rumors) and Atlas Macro (business cycle) see only what you
see. Check what they hold and why under *Rivals*.

Type `note TEXT` on your turn to say something to the table. Catalyst listens:
talk a stock up or down and it may follow for a few weeks, more readily if you
are beating the index.

## Playing against a chatbot (Claude or another LLM)

Any human seat can be played by a chatbot through files, so the chatbot never
needs the save file (which holds hidden information). Answer "y" to *Is NAME
played by an AI chatbot?* when setting up a game, or type `chatbot` during a
player's turn to hand that seat over.

The game then keeps a folder `handoff/<NAME>/`. Give the chatbot access to
that folder only:

- `README.md`: rules, order format and everything that never changes (read once)
- `turn.md`: this week's briefing: account, market table, everything new since its
  last turn, calendar, economy, track records, rivals and the results of its last orders
- `companies.md`: compact snapshot of every company, to look at only when needed
- `memo.md`: the chatbot's own notes, replaced whenever its orders include `memo` lines
- `orders.txt`: written by the chatbot, for example:

  ```
  WEEK 12
  memo BANK long on rate cuts; exit if PMI < 48.
  note Rates look set to fall.
  buy BANK 15000
  sell TECH 50%
  tbills buy all
  END
  ```

- `results.md`: what happened to its last orders

The files are made for long games: they are replaced each week, never appended
to, and news appears only once, so a week costs about 3-4k characters of
reading (roughly 1-1.5k tokens) however long the game runs.

On the chatbot's turn the game writes the briefing and waits. Tell the chatbot
"it's your turn", and the game picks up `orders.txt` by itself once the chatbot
saves it. If the file has a mistake, nothing is traded, `results.md` explains
why, and the chatbot writes the file again. Press Ctrl+C while waiting to skip
its turn, play the turn yourself, save, or quit.

The briefings are made from the same screens a human player sees, so they
contain nothing hidden.

## Development

```bash
python3 -m pytest tests
```

```bash
python3 scripts/benchmark.py 30 104
```

The benchmark plays games without a human and compares each AI fund (and a
random trader) with holding the index.

```bash
python3 scripts/diagnose.py 20 104
```

The diagnostic measures what a player would notice: how well earnings-week moves
match the surprise, index volatility, whether rate expectations contradict the
last decision, analyst ratings against their targets, repeated rumors, and
columns that should change (52w, epsYoY, borrow fee).

The old game, including the fantasy content that is coming back one piece at a
time, is in `archive/` — see `archive/README.md`.
