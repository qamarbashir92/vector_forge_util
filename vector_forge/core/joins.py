"""Table Join match report + Spatial Join options (pure Python, unit-testable)."""

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

_LEADING_ZEROS = re.compile(r"^0+(?=.)")


def normalize_key(value, trim=True, ignore_case=True, strip_zeros=True):
    """Key used for matching. ``None`` / NULL / empty stay ``None``.

    Numbers like ``12.0`` become ``"12"`` so integer and decimal keys match."""
    if value is None:
        return None
    try:
        if value.isNull():  # QVariant NULL
            return None
    except AttributeError:
        pass
    if isinstance(value, bool):
        text = str(value)
    elif isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value)
    if trim:
        text = text.strip()
    if ignore_case:
        text = text.lower()
    if strip_zeros:
        text = _LEADING_ZEROS.sub("", text)
    return text if text != "" else None


def normalize_expression(field_ref: str, trim=True, ignore_case=True,
                         strip_zeros=True) -> str:
    """QGIS expression that matches ``normalize_key`` (used to build join keys
    with ``native:fieldcalculator``). ``field_ref`` is a quoted field name."""
    expr = f"to_string({field_ref})"
    expr = f"if(right({expr}, 2) = '.0', left({expr}, length({expr}) - 2), {expr})"
    if trim:
        expr = f"trim({expr})"
    if ignore_case:
        expr = f"lower({expr})"
    if strip_zeros:
        expr = f"regexp_replace({expr}, '^0+(?=.)', '')"
    return f"nullif({expr}, '')"


@dataclass
class MatchReport:
    layer_total: int = 0
    table_total: int = 0
    matched: int = 0                 # layer features with a table match
    unmatched_layer: List = field(default_factory=list)   # layer keys w/o match
    unused_table: List = field(default_factory=list)      # table keys never used
    duplicate_table_keys: List = field(default_factory=list)
    null_layer_keys: int = 0
    null_table_keys: int = 0
    type_note: str = ""

    def warnings(self) -> List[str]:
        w = []
        if self.unmatched_layer:
            w.append(f"{len(self.unmatched_layer):,} layer feature(s) have no match")
        if self.unused_table:
            w.append(f"{len(self.unused_table):,} table key(s) are not used")
        if self.duplicate_table_keys:
            w.append(f"{len(self.duplicate_table_keys):,} key(s) appear more than once "
                     "in the table (only the first row is joined)")
        if self.null_layer_keys:
            w.append(f"{self.null_layer_keys:,} layer feature(s) have an empty key")
        if self.type_note:
            w.append(self.type_note)
        return w


def match_report(layer_keys: Iterable, table_keys: Iterable, normalize: bool = True,
                 layer_type: str = "", table_type: str = "") -> MatchReport:
    """Compare raw key values of the layer and the table."""
    norm = normalize_key if normalize else (lambda v: _plain(v))
    lk = [norm(v) for v in layer_keys]
    tk = [norm(v) for v in table_keys]
    rep = MatchReport(layer_total=len(lk), table_total=len(tk))
    rep.null_layer_keys = sum(1 for k in lk if k is None)
    rep.null_table_keys = sum(1 for k in tk if k is None)
    tcount = Counter(k for k in tk if k is not None)
    rep.duplicate_table_keys = sorted(k for k, n in tcount.items() if n > 1)
    used = set()
    unmatched = []
    for k in lk:
        if k is None:
            continue
        if k in tcount:
            rep.matched += 1
            used.add(k)
        else:
            unmatched.append(k)
    rep.unmatched_layer = unmatched
    rep.unused_table = sorted(k for k in tcount if k not in used)
    if layer_type and table_type and layer_type != table_type:
        rep.type_note = (f"Key types differ (layer: {layer_type}, table: {table_type})"
                         + ("; keys are compared as normalized text" if normalize
                            else "; tick 'Normalize keys' or values may not match"))
    return rep


def _plain(v):
    if v is None:
        return None
    try:
        if v.isNull():
            return None
    except AttributeError:
        pass
    return v


# ---------------------------------------------------------- spatial join
PREDICATES = ("intersect", "contain", "equal", "touch", "overlap", "are within", "cross")

SPATIAL_MODES = (
    ("attributes", "Attributes of matching features"),
    ("summary", "Summary of matching features (count, sum, mean...)"),
    ("nearest", "Nearest feature(s) and distance"),
)

ATTR_METHODS = ("One feature per match (one-to-many)",
                "First match only (one-to-one)",
                "Largest overlap only (one-to-one)")

SUMMARIES = ("count", "unique", "min", "max", "range", "sum", "mean", "median",
             "stddev", "minority", "majority", "q1", "q3", "iqr", "empty", "filled",
             "min_length", "max_length", "mean_length")
DEFAULT_SUMMARIES = ("count", "sum", "mean")


def summary_indexes(names: Iterable[str]) -> List[int]:
    return [SUMMARIES.index(n) for n in names if n in SUMMARIES]


def predicate_indexes(names: Iterable[str]) -> List[int]:
    return [PREDICATES.index(n) for n in names if n in PREDICATES]


def clean_prefix(prefix: Optional[str]) -> str:
    return re.sub(r"[^\w]", "_", (prefix or "").strip())
