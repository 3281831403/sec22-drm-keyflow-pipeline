"""Request validation and result assembly.

A request must carry exactly the three documented fields: a known ``pack``,
an integer ``min_score`` inside ``0..SCORE_MAX`` and an integer ``limit``
inside ``1..LIMIT_MAX`` (booleans are not integers).  Anything else is refused
before the index or the store is touched, so a rejected request moves no
statistics and changes no bytes.

Assembly walks only the postings of the requested pack, applies the score
floor first, orders the survivors best first (title ascending breaks ties) and
trims to the limit.  A cache miss costs one unit for the request plus one unit
per emitted hit; a cache hit costs nothing.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = index_mod.SCORE_MAX
LIMIT_MAX = 50

_FIELDS = ("pack", "min_score", "limit")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    level = spec["pack"]
    if not isinstance(level, str) or level not in index_mod.LEVEL_BY_NAME:
        return False, "bad_level"
    floor = spec["min_score"]
    if not _is_int(floor) or not (0 <= floor <= SCORE_MAX):
        return False, "bad_floor"
    limit = spec["limit"]
    if not _is_int(limit) or not (1 <= limit <= LIMIT_MAX):
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["title"],
        "pack": name,
        "score": score,
        "kbps": record["kbps"],
    }


def run(index_obj, store, spec, meter=None):
    """Assemble the hits for a validated request."""
    meter = meter if meter is not None else Meter()
    cached = store.get(spec)
    if cached is not None:
        return cached

    name = spec["pack"]
    floor = spec["min_score"]
    limit = spec["limit"]
    level = index_mod.LEVEL_BY_NAME[name]
    records = index_obj["records"]

    meter.charge(1)
    picked = []
    for record_id in index_obj["postings"][name]:
        record = records[record_id]
        score = index_mod.score_of(record, level)
        if score < floor:
            continue
        picked.append((score, record["title"], record["kbps"]))
    picked.sort(key=lambda triple: (-triple[0], triple[1]))
    hits = [
        {"id": title, "pack": name, "score": score, "kbps": kbps}
        for score, title, kbps in picked[:limit]
    ]
    meter.charge(len(hits))
    store.put(spec, hits)
    return hits
