"""Scores and per level postings for the content key rotation planner.

A title is filed under a target key pack only when it clears that pack's
thresholds (``bits >= level bits`` and ``keys <= level max_keys``), so a plan
walks only the candidates that could ever qualify instead of the whole
library.  The score is the integer level budget formula, clamped to
``0..SCORE_MAX``.

Serialisation is a compact, self describing and fully deterministic binary
format (no wall clock fields): the same index always produces the same bytes,
and a round trip restores an index that re-serialises byte for byte.

Build work is charged one unit per accepted title; query work is charged by
the query stage.
"""

from __future__ import annotations

from . import Meter
from .ingest import KINDS

LEVELS = (
    {"name": "k128", "bits": 128, "max_keys": 8, "kbps": 1200},
    {"name": "k192", "bits": 192, "max_keys": 12, "kbps": 2400},
    {"name": "k256", "bits": 256, "max_keys": 16, "kbps": 4000},
    {"name": "k384", "bits": 384, "max_keys": 24, "kbps": 6000},
    {"name": "k512", "bits": 512, "max_keys": 32, "kbps": 9000},
)

LEVEL_BY_NAME = {level["name"]: level for level in LEVELS}

SCORE_MAX = 1000

_MAGIC = b"DRM1"
_SCHEME_CODE = {name: index for index, name in enumerate(KINDS)}
_SCHEME_NAME = {index: name for name, index in _SCHEME_CODE.items()}


def eligible(record, level):
    """True when a title clears a key pack's thresholds."""
    return record["bits"] >= level["bits"] and record["keys"] <= level["max_keys"]


def score_of(record, level):
    """Integer predicted score for one title at one key pack."""
    rate = min(record["kbps"], level["kbps"])
    penalty = 4 * max(0, record["keys"] - level["max_keys"] // 2)
    score = 250 + (750 * rate) // level["kbps"] - penalty
    if score < 0:
        return 0
    if score > SCORE_MAX:
        return SCORE_MAX
    return score


def _structure(records, postings):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File each title under every key pack it qualifies for."""
    meter = meter if meter is not None else Meter()
    postings = {level["name"]: [] for level in LEVELS}
    for record in records:
        meter.charge(1)
        for level in LEVELS:
            if eligible(record, level):
                postings[level["name"]].append(record["id"])
    return _structure(records, postings)


def _encode_varint(value):
    chunks = bytearray()
    while value >= 0x80:
        chunks.append((value & 0x7F) | 0x80)
        value >>= 7
    chunks.append(value)
    return bytes(chunks)


def _decode_varint(data, offset):
    value = 0
    shift = 0
    while True:
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return value, offset
        shift += 7


def _encode_text(text):
    raw = text.encode("utf-8")
    return _encode_varint(len(raw)) + raw


def _decode_text(data, offset):
    length, offset = _decode_varint(data, offset)
    text = data[offset:offset + length].decode("utf-8")
    return text, offset + length


def serialize(index_obj):
    """Write the index out as deterministic, compact bytes."""
    records = index_obj["records"]
    out = bytearray()
    out += _MAGIC
    out += _encode_varint(len(records))
    for record in records:
        out += _encode_text(record["title"])
        out.append(_SCHEME_CODE[record["scheme"]])
        out += _encode_varint(record["bits"])
        out += _encode_varint(record["keys"])
        out += _encode_varint(record["kbps"])
        out += _encode_varint(record["ttl"])
    for level in LEVELS:
        ids = index_obj["postings"][level["name"]]
        out += _encode_varint(len(ids))
        previous = 0
        for record_id in ids:
            out += _encode_varint(record_id - previous)
            previous = record_id
    return bytes(out)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output.

    Any truncated or corrupted payload is reported as ``ValueError`` rather
    than leaking a low level decoding error.
    """
    if not isinstance(data, (bytes, bytearray)) or data[: len(_MAGIC)] != _MAGIC:
        raise ValueError("unknown index payload")
    try:
        offset = len(_MAGIC)
        count, offset = _decode_varint(data, offset)
        records = []
        for record_id in range(count):
            title, offset = _decode_text(data, offset)
            scheme = _SCHEME_NAME[data[offset]]
            offset += 1
            bits, offset = _decode_varint(data, offset)
            keys, offset = _decode_varint(data, offset)
            kbps, offset = _decode_varint(data, offset)
            ttl, offset = _decode_varint(data, offset)
            records.append(
                {"id": record_id, "title": title, "scheme": scheme,
                 "bits": bits, "keys": keys, "kbps": kbps, "ttl": ttl}
            )
        postings = {}
        for level in LEVELS:
            length, offset = _decode_varint(data, offset)
            ids = []
            previous = 0
            for _ in range(length):
                delta, offset = _decode_varint(data, offset)
                previous += delta
                ids.append(previous)
            postings[level["name"]] = ids
        return _structure(records, postings)
    except (IndexError, KeyError, ValueError, UnicodeDecodeError) as exc:
        raise ValueError("corrupt index payload") from exc
