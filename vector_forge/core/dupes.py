"""Duplicate Finder logic (pure Python, unit-testable)."""

from typing import Dict, List, Optional, Sequence

KEEP_RULES = (
    ("first", "Keep first (lowest feature id)"),
    ("last", "Keep last (highest feature id)"),
    ("largest", "Keep largest (area / length)"),
    ("most_filled", "Keep the one with most filled attributes"),
)


def attr_key(values: Sequence, ignore_case: bool = True, trim: bool = True):
    """Hashable key for a feature's attribute values (NULLs compare equal)."""
    out = []
    for v in values:
        if v is None:
            out.append(None)
            continue
        try:
            if v.isNull():
                out.append(None)
                continue
        except AttributeError:
            pass
        if isinstance(v, str):
            s = v.strip() if trim else v
            out.append(s.lower() if ignore_case else s)
        elif isinstance(v, float) and v.is_integer():
            out.append(int(v))
        else:
            out.append(v if isinstance(v, (int, float, bool, bytes)) else str(v))
    return tuple(out)


def group(keys: Dict[int, object]) -> List[List[int]]:
    """Groups (2+ members, sorted ids) of features sharing a key, ordered by
    their first feature id. ``None`` keys never group."""
    buckets: Dict[object, List[int]] = {}
    for fid, k in keys.items():
        if k is not None:
            buckets.setdefault(k, []).append(fid)
    groups = [sorted(g) for g in buckets.values() if len(g) > 1]
    return sorted(groups, key=lambda g: g[0])


def choose_keeper(fids: Sequence[int], rule: str = "first",
                  sizes: Optional[Dict[int, float]] = None,
                  filled: Optional[Dict[int, int]] = None) -> int:
    fids = sorted(fids)
    if rule == "last":
        return fids[-1]
    if rule == "largest" and sizes:
        return max(fids, key=lambda f: (sizes.get(f, 0.0), -f))
    if rule == "most_filled" and filled:
        return max(fids, key=lambda f: (filled.get(f, 0), -f))
    return fids[0]


def to_remove(groups: Sequence[Sequence[int]], rule: str = "first",
              sizes: Optional[Dict[int, float]] = None,
              filled: Optional[Dict[int, int]] = None) -> List[int]:
    """Feature ids to delete so that one feature per group stays."""
    out = []
    for g in groups:
        keep = choose_keeper(g, rule, sizes, filled)
        out.extend(f for f in g if f != keep)
    return sorted(out)


def summary(groups: Sequence[Sequence[int]]) -> str:
    extra = sum(len(g) - 1 for g in groups)
    if not groups:
        return "No duplicates found."
    return f"{len(groups):,} duplicate group(s), {extra:,} extra feature(s)."
