"""A saved game continues exactly as the original would have."""
import os
import tempfile

import helpers  # noqa: F401
from investsim import accounts
from investsim.engine import new_game
from investsim.save import load_game, save_game


def test_round_trip_continues_identically():
    g = new_game(["P"], weeks=30, seed=21, ai=True)
    accounts.buy(g.state, g.state.accounts[0], "TECH", 30000)
    for _ in range(5):
        g.step()
    path = os.path.join(tempfile.mkdtemp(), "s.json")
    save_game(g, path)
    h = load_game(path)
    for _ in range(10):
        g.step()
        h.step()
    assert [c.price for c in g.state.companies.values()] == [c.price for c in h.state.companies.values()]
    assert accounts.equity(g.state, g.state.accounts[0]) == accounts.equity(h.state, h.state.accounts[0])


if __name__ == "__main__":
    test_round_trip_continues_identically()
    print("ok")
