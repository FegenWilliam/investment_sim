"""Save/load games as JSON."""
import json
from dataclasses import fields, is_dataclass

from .engine import Game
from .models import (Account, AnalystCall, Company, EarningsReport, GameState, InsiderTrade, Macro, Management,
                     NewsItem, PlannedAction, Rumor, Storyline)

SAVE_VERSION = 2
_CLASSES = {cls.__name__: cls for cls in (Account, AnalystCall, Company, EarningsReport, GameState, InsiderTrade,
                                          Macro, Management, NewsItem, PlannedAction, Rumor, Storyline)}


def _encode(obj):
    if is_dataclass(obj):
        out = {"__class__": type(obj).__name__}
        for f in fields(obj):
            out[f.name] = _encode(getattr(obj, f.name))
        return out
    if isinstance(obj, dict):
        return {k: _encode(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_encode(v) for v in obj]
    return obj


def _decode(obj):
    if isinstance(obj, dict):
        name = obj.get("__class__")
        if name:
            cls = _CLASSES[name]
            known = {f.name for f in fields(cls)}
            return cls(**{k: _decode(v) for k, v in obj.items() if k in known})
        return {k: _decode(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decode(v) for v in obj]
    return obj


def save_game(game: Game, path: str) -> None:
    game.capture_rng()
    with open(path, "w") as f:
        json.dump({"version": SAVE_VERSION, "state": _encode(game.state)}, f)


class OldSaveError(Exception):
    pass


def load_game(path: str) -> Game:
    with open(path) as f:
        data = json.load(f)
    if not isinstance(data, dict) or data.get("version") != SAVE_VERSION:
        raise OldSaveError("This save file is from the old version of the game. Play it with "
                           "'python3 archive/legacy_investment_sim.py'.")
    return Game.from_state(_decode(data["state"]))
