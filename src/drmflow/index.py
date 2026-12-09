"""Scores and per level postings for the content key rotation planner.

Every accepted title is filed under each target key pack, so a plan can
walk the short list for its level instead of the whole library.  The score is
worked out from the budget the level receives.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the level table is
still moving.

One unit is charged per title and key pack placement.
"""

from __future__ import annotations

import json
import time

from . import Meter

LEVELS = (
    {"name": "k128", "bits": 128, "max_keys": 8, "kbps": 1200},
    {"name": "k192", "bits": 192, "max_keys": 12, "kbps": 2400},
    {"name": "k256", "bits": 256, "max_keys": 16, "kbps": 4000},
    {"name": "k384", "bits": 384, "max_keys": 24, "kbps": 6000},
    {"name": "k512", "bits": 512, "max_keys": 32, "kbps": 9000},
)

LEVEL_BY_NAME = {level["name"]: level for level in LEVELS}

SCORE_MAX = 1000

_MAGIC = "DRM1"


def score_of(record, level):
    """Predicted score for one title at one key pack."""
    return round(250 + 750 * record["kbps"] / level["kbps"], 3)


def _structure(records, postings):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every title under every key pack; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {level["name"]: [] for level in LEVELS}
    for record in records:
        for level in LEVELS:
            meter.charge(1)
            postings[level["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "written_at": round(time.time(), 6),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
