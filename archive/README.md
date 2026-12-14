# Archive — features to reimplement later

The game was rebuilt around a realistic stock market (see `investsim/`).
The fantasy content below was **removed on purpose, not abandoned**: the plan is
to get normal stocks and investments right first, then bring these back on top
of the new engine.

`legacy_investment_sim.py` is the complete old game (runs on its own:
`python3 archive/legacy_investment_sim.py`). `legacy_scandal_templates.py` is an
old, unused copy of its news templates.

## TO REIMPLEMENT: fantasy investments

| Investment | Old rules | Problem to solve when bringing it back |
|---|---|---|
| **Elf Queen's "Water"** | $4,000/vial; every 6 weeks the price doubles or halves (50/50), countdown visible | Expected value +25% per change, and the visible countdown let you hold it for just the one week before each change. |
| **Void Stocks** | Each week 50% copy a random company's price, 50% "void" ($0); shares that live through 5 void weeks are deleted | Price jumped between ~$85 and ~$666, so buying only when it copied a cheap company won on average. |
| **Void Catalyst** | One unit exists, price only ever rises 5–10%/week, auto-sells after 4 weeks, ownership rotates between players | Guaranteed profit; price compounded forever even when unowned (billions after a few years). |

## TO REIMPLEMENT: fantasy market content

- **Void market events**: *Void Invasion* (every company except one crashes ~99%) and
  *Void Blessing* (one company +200%).
- Unused fantasy industries in the old news text: Golem Manufacturing, Magical Publishing,
  Divine Services.

## BROUGHT BACK

- **Quantum Singularity**, rebuilt as a permanent weekly coin flip: $1,000 a unit, cash only,
  never sellable and not counted in net worth (that kills the old borrowing loop). Each week
  it gives or eats the current rate x $1,000 per unit, 50/50; both rates start at 2% and the
  side that fires rises 0.2-0.5%, up to 10%. See the main README and `investsim/quantum.py`.
- **Blue Energy Industries (BLUE)**, rebuilt as the split-demand company: $100, bulk mana
  (60%, like an energy company) plus household mana (40%, defensive, crazes and scares).
  The split moves with the news; monthly Household Mana Sales. The old dark scandals
  (soul trafficking, deadly mana sickness) were replaced with lighter ones. See the main
  README and `investsim/segments.py`.
- **Out of This World Enterprises (OOTW)** — rebuilt as the weekly-findings lottery stock:
  $500, ~80% yearly volatility, 3 findings announced every week, worst week −33%, average
  ~10% a year with a skewed payoff. See the main README and `investsim/findings.py`.

## Also removed in the rebuild (not fantasy)

- **Slippage Bank** (pool of everyone's trading costs you could borrow from at 2%/week, with no
  margin calls) — it bypassed the new 2x leverage cap.
- **Collateral deposits** — replaced by normal margin rules: cash is your collateral.
- Separate **loans** menu — buying beyond your cash now simply uses margin.
