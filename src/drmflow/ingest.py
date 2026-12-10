"""Intake for raw key manifest line lines.

Intake is strict: a line must be ``key|scheme|bits|keys|kbps|ttl`` with every
field inside its documented range.  The first check that fails decides the
rejection code, so every rejected line is accounted under exactly one reason:

    bad_fields  segment count is not six
    bad_key     key does not match ``[a-z][a-z0-9_-]{1,15}``
    bad_kind    scheme (case insensitive) is not one of KINDS
    bad_bits    bits field is not digits, out of range or not a multiple of 64
    bad_keys    keys field is not digits or outside 1..64
    bad_kbps    kbps field is not digits or outside 200..80000
    bad_ttl     ttl field is not digits or outside 60..86400

Accepted schemes are normalised to lower case.  ids are assigned in acceptance
order starting at 0.

One unit is charged per examined line, whether it is accepted or rejected.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("cenc", "cbcs", "aesctr", "smpte")

INT_FIELDS = ("bits", "keys", "kbps", "ttl")
RULES = {
    "bits": (128, 8192, 64),
    "keys": (1, 64, 1),
    "kbps": (200, 80000, 1),
    "ttl": (60, 86400, 1),
}
NFIELDS = 6

_KEY_RE = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS_RE = re.compile(r"[0-9]{1,7}\Z")


def clean_kind(kind):
    """Normalise a protection scheme spelling for display."""
    return kind.lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def parse_lines(lines, meter=None):
    """Split raw lines into validated records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the
    number of lines dropped for it; ids are assigned in acceptance order
    starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        parts = line.strip().split("|")
        if len(parts) != NFIELDS:
            _bump(reasons, "bad_fields")
            continue
        key, kind_text = parts[0], parts[1]
        if not _KEY_RE.match(key):
            _bump(reasons, "bad_key")
            continue
        kind = clean_kind(kind_text)
        if kind not in KINDS:
            _bump(reasons, "bad_kind")
            continue
        values = {}
        reason = ""
        for name, text in zip(INT_FIELDS, parts[2:]):
            if not _DIGITS_RE.match(text):
                reason = "bad_" + name
                break
            value = int(text)
            low, high, step = RULES[name]
            if (step > 1 and value % step) or not (low <= value <= high):
                reason = "bad_" + name
                break
            values[name] = value
        if reason:
            _bump(reasons, reason)
            continue
        record = {"id": len(records), "title": key, "scheme": kind}
        record.update(values)
        records.append(record)
    return records, reasons
