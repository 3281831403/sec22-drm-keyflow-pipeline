"""Run summary.

The summary stays small and flat: counters plus the busiest protection
schemes.  It contains no wall clock or other ambient state, so the same state
renders to the same text byte for byte, and a rerun of the same batch produces
the same summary.
"""

from __future__ import annotations

import json


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    records = state["records"]

    per_kind = {}
    key_total = 0
    for record in records:
        name = record["scheme"]
        per_kind[name] = per_kind.get(name, 0) + 1
        key_total += record["keys"]
    busiest = sorted(per_kind.items(), key=lambda pair: (-pair[1], pair[0]))[:3]

    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    cache_stats = state["cache"].stats()
    return {
        "titles": accepted,
        "rejected": rejected,
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": accepted + rejected,
        "indexed": int(state["index"].get("indexed", 0)),
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_schemes": [[name, count] for name, count in busiest],
        "keys": key_total,
        "version": "1",
    }


def render(report):
    """Render a summary as deterministic text."""
    return json.dumps(report, sort_keys=True, separators=(",", ":"))
