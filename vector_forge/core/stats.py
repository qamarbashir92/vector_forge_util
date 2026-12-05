"""Statistics Summary (pure Python, unit-testable)."""

import math
from collections import Counter
from typing import Dict, Iterable, List, Sequence

NUMERIC_COLUMNS = ("count", "filled", "null", "unique", "min", "max", "range",
                   "sum", "mean", "median", "stddev")
TEXT_COLUMNS = ("count", "filled", "null", "unique", "min", "max", "min_length",
                "max_length", "most_common")


def _is_null(v) -> bool:
    if v is None:
        return True
    try:
        return bool(v.isNull())
    except AttributeError:
        return isinstance(v, float) and math.isnan(v)


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def summarize(values: Iterable) -> Dict[str, object]:
    """Statistics for one column. Numeric if every non-NULL value is a number."""
    vals = list(values)
    filled = [v for v in vals if not _is_null(v)]
    out: Dict[str, object] = {"count": len(vals), "filled": len(filled),
                              "null": len(vals) - len(filled)}
    try:
        out["unique"] = len(set(filled))
    except TypeError:
        out["unique"] = len({str(v) for v in filled})
    if filled and all(_is_number(v) for v in filled):
        nums = sorted(float(v) for v in filled)
        n = len(nums)
        total = math.fsum(nums)
        mean = total / n
        mid = n // 2
        median = nums[mid] if n % 2 else (nums[mid - 1] + nums[mid]) / 2
        var = math.fsum((x - mean) ** 2 for x in nums) / (n - 1) if n > 1 else 0.0
        out.update(min=nums[0], max=nums[-1], range=nums[-1] - nums[0], sum=total,
                   mean=mean, median=median, stddev=math.sqrt(var), numeric=True)
        return out
    out["numeric"] = False
    if filled:
        texts = [str(v) for v in filled]
        lens = [len(t) for t in texts]
        out.update(min=min(texts), max=max(texts), min_length=min(lens),
                   max_length=max(lens))
        common = Counter(texts).most_common(1)[0]
        out["most_common"] = f"{common[0]} ({common[1]})"
    return out


def group_by(rows: Sequence[tuple], n_group_cols: int = 1) -> Dict[tuple, List[tuple]]:
    """Split ``rows`` (group values first, then measure values) by group key."""
    out: Dict[tuple, List[tuple]] = {}
    for r in rows:
        key = tuple(None if _is_null(v) else v for v in r[:n_group_cols])
        out.setdefault(key, []).append(r[n_group_cols:])
    return out


def table(field_values: Dict[str, List], fields: Sequence[str]) -> List[List]:
    """Rows ``[field, count, filled, null, unique, min, max, mean, sum, std]``."""
    rows = []
    for f in fields:
        s = summarize(field_values.get(f, []))
        rows.append([f, s["count"], s["filled"], s["null"], s["unique"],
                     s.get("min"), s.get("max"), s.get("mean"), s.get("sum"),
                     s.get("stddev"), s.get("median"), s.get("most_common")])
    return rows


TABLE_HEADERS = ["Field", "Count", "Filled", "NULL", "Unique", "Min", "Max",
                 "Mean", "Sum", "Std dev", "Median", "Most common"]


def grouped_table(rows: Sequence[tuple], group_fields: Sequence[str],
                  measure_fields: Sequence[str], stats: Sequence[str]) -> tuple:
    """Group-by summary. Returns ``(headers, rows)``; one output row per group
    with ``count`` plus ``<field>_<stat>`` columns."""
    groups = group_by(rows, len(group_fields))
    headers = list(group_fields) + ["count"]
    for f in measure_fields:
        headers += [f"{f}_{s}" for s in stats]
    out = []
    for key in sorted(groups, key=lambda k: tuple("" if v is None else str(v) for v in k)):
        members = groups[key]
        row = list(key) + [len(members)]
        for i, _f in enumerate(measure_fields):
            s = summarize(m[i] for m in members)
            row += [s.get(st) for st in stats]
        out.append(row)
    return headers, out


def fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        if math.isnan(v):
            return ""
        return f"{v:,.4f}".rstrip("0").rstrip(".") if not v.is_integer() else f"{int(v):,}"
    if isinstance(v, int) and not isinstance(v, bool):
        return f"{v:,}"
    return str(v)
