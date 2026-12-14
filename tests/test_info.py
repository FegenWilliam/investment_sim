"""Rumors get graded, and the AI funds only read public information."""
import inspect
import re

import helpers  # noqa: F401
from investsim import ai, handoff, news
from investsim.engine import new_game
from investsim.models import Rumor

HIDDEN = ["core_eps", "base_growth", "growth_boost", "accounting_inflation", "competence",
          "honesty", "sector_demand", "macro.regime", "state.planned", "state.storylines", "rumors[", ".fact"]


def test_rumor_grading():
    g = new_game(["P"], weeks=10, seed=4, ai=False)
    st = g.state
    before = list(st.outlet_stats.get("The Ledger", [0, 0]))
    st.rumors.append(Rumor(id=st.new_id(), week=st.week, outlet="The Ledger", ticker="TECH",
                           fact="test-fact", direction=1, headline="x", deadline=st.week + 5))
    news.resolve_fact(st, "test-fact", 1)
    assert st.outlet_stats["The Ledger"] == [before[0] + 1, before[1] + 1]


def test_fabrications_expire_as_false():
    g = new_game(["P"], weeks=10, seed=4, ai=False)
    st = g.state
    before = list(st.outlet_stats.get("StreetBuzz", [0, 0]))
    r = Rumor(id=st.new_id(), week=st.week, outlet="StreetBuzz", ticker="TECH",
              fact="", direction=-1, headline="x", deadline=st.week - 1)
    st.rumors.append(r)
    news.expire_rumors(st)
    assert r.resolved and r.correct is False
    assert st.outlet_stats["StreetBuzz"] == [before[0], before[1] + 1]


def test_ai_strategies_use_public_view_only():
    src = inspect.getsource(ai)
    # strategy code must not peek at hidden company/macro truth
    for word in HIDDEN:
        assert word not in src, "ai.py reads hidden field %r" % word


def test_chatbot_briefings_use_public_view_only():
    src = inspect.getsource(handoff)
    for word in HIDDEN + ["accuracy", "fabrication", "leak_rate", "skill", "herding", "regime"]:
        assert word not in src, "handoff.py reads hidden field %r" % word
    for fn in ai.STRATEGIES.values():
        params = list(inspect.signature(fn).parameters)
        assert params[0] == "v", fn.__name__
    assert not re.search(r"state\.companies\[[^\]]+\]\.(?!price)", src)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
