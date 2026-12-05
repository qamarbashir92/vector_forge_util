"""Compare Layers logic (pure Python, unit-testable).

Features of the old and new layer are matched by an ID field. Attributes are
compared here; geometry equality is decided on the QGIS side and passed in.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

ADDED, DELETED, CHANGED, SAME = "added", "deleted", "changed", "same"


@dataclass
class Change:
    key: object
    kind: str                         # added / deleted / changed / same
    attr_changes: List[tuple] = field(default_factory=list)  # (field, old, new)
    geom_changed: bool = False
    geom_note: str = ""
    old_fid: Optional[int] = None
    new_fid: Optional[int] = None

    @property
    def detail(self) -> str:
        parts = []
        if self.geom_changed:
            parts.append("geometry" + (f" ({self.geom_note})" if self.geom_note else ""))
        for f, o, n in self.attr_changes[:6]:
            parts.append(f"{f}: {_fmt(o)} → {_fmt(n)}")
        if len(self.attr_changes) > 6:
            parts.append(f"+{len(self.attr_changes) - 6} more")
        return "; ".join(parts)

    @property
    def what(self) -> str:
        if self.kind != CHANGED:
            return self.kind
        if self.geom_changed and self.attr_changes:
            return "changed (geom + attr)"
        return "changed (geom)" if self.geom_changed else "changed (attr)"


def _fmt(v) -> str:
    if v is None:
        return "NULL"
    s = str(v)
    return repr(s) if isinstance(v, str) else s


def _norm(v):
    if v is None:
        return None
    try:
        if v.isNull():
            return None
    except AttributeError:
        pass
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def compare_attrs(old: Dict[str, object], new: Dict[str, object],
                  fields: Sequence[str]) -> List[tuple]:
    out = []
    for f in fields:
        o, n = _norm(old.get(f)), _norm(new.get(f))
        if o != n:
            out.append((f, o, n))
    return out


def common_fields(old_fields: Sequence[str], new_fields: Sequence[str],
                  id_field: str, ignore: Sequence[str] = ()) -> List[str]:
    skip = {id_field.lower(), "fid"} | {i.lower() for i in ignore}
    newset = {n.lower() for n in new_fields}
    return [f for f in old_fields if f.lower() in newset and f.lower() not in skip]


def diff(old: Dict[object, dict], new: Dict[object, dict], fields: Sequence[str],
         geom_changed: Optional[Dict[object, tuple]] = None) -> List[Change]:
    """``old`` / ``new`` = {id_value: {"fid": int, "attrs": {field: value}}}.

    ``geom_changed`` = {id_value: (changed: bool, note: str)} for ids in both."""
    geom_changed = geom_changed or {}
    out: List[Change] = []
    for k, o in old.items():
        if k not in new:
            out.append(Change(k, DELETED, old_fid=o.get("fid")))
            continue
        n = new[k]
        ac = compare_attrs(o.get("attrs", {}), n.get("attrs", {}), fields)
        gc, note = geom_changed.get(k, (False, ""))
        kind = CHANGED if (ac or gc) else SAME
        out.append(Change(k, kind, ac, gc, note, o.get("fid"), n.get("fid")))
    for k, n in new.items():
        if k not in old:
            out.append(Change(k, ADDED, new_fid=n.get("fid")))
    order = {ADDED: 0, DELETED: 1, CHANGED: 2, SAME: 3}
    out.sort(key=lambda c: (order[c.kind], str(c.key)))
    return out


def counts(changes: Sequence[Change]) -> Dict[str, int]:
    c = {ADDED: 0, DELETED: 0, CHANGED: 0, SAME: 0}
    for ch in changes:
        c[ch.kind] += 1
    return c


def duplicate_ids(keys: Sequence) -> List:
    seen, dup = set(), set()
    for k in keys:
        if k in seen:
            dup.add(k)
        seen.add(k)
    return sorted(dup, key=str)
