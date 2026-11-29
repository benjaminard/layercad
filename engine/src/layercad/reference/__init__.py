"""Real-world sizes: batteries, boards, IKEA storage, hardware, balls...

    size("aa_battery").d            -> 14.5
    find("battery")                 -> matching entries
Each entry says how sure the number is ("spec" vs "typical"); measure anything tight.
User additions go in ~/.layercad/sizes.toml (same format).
"""

from __future__ import annotations

import tomllib
from importlib import resources
from types import SimpleNamespace
from typing import Any


def _all() -> dict[str, dict[str, Any]]:
    data = tomllib.loads((resources.files(__package__) / "sizes.toml").read_text())
    from ..config import home

    user = home() / "sizes.toml"
    if user.exists():
        data.update(tomllib.loads(user.read_text()))
    return data


def size(key: str) -> SimpleNamespace:
    """One entry as an object: size("credit_card").width."""
    data = _all()
    if key not in data:
        close = [k for k in data if key.lower() in k or k in key.lower()]
        raise KeyError(f"no size '{key}'" + (f"; did you mean {close}?" if close else
                                             f"; known: {sorted(data)}"))
    return SimpleNamespace(key=key, **data[key])


def find(query: str = "") -> list[dict[str, Any]]:
    q = query.lower().split()
    out = []
    for k, v in _all().items():
        hay = (k + " " + " ".join(str(x) for x in v.values())).lower()
        if all(w in hay for w in q):
            out.append({"key": k, **v})
    return out
