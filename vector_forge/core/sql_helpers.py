"""Pure-Python helpers for Spatial SQL (QGIS Virtual Layers / SpatiaLite)
and QGIS expression formatting. No QGIS imports: unit-testable."""

import re
from typing import Dict, List, Sequence

_ALIAS_RE = re.compile(r"[^0-9A-Za-z_]+")
_FORBIDDEN_SQL_RE = re.compile(
    r"^\s*(insert|update|delete|drop|alter|create|attach|detach|pragma|replace|vacuum)\b",
    re.IGNORECASE)


def quote_identifier(name: str) -> str:
    """SQL identifier quoting: a"b -> "a""b"."""
    return '"' + str(name).replace('"', '""') + '"'


def quote_literal(value) -> str:
    """SQL/QGIS-expression literal quoting."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def make_alias(name: str, taken: Sequence[str] = ()) -> str:
    """Create a safe, unique SQL table alias from a layer name."""
    base = _ALIAS_RE.sub("_", name or "").strip("_").lower() or "layer"
    if base[0].isdigit():
        base = "l_" + base
    alias, i = base, 2
    lowered = {t.lower() for t in taken}
    while alias.lower() in lowered:
        alias = f"{base}_{i}"
        i += 1
    return alias


def assign_aliases(layer_names: Sequence[str]) -> List[str]:
    out: List[str] = []
    for n in layer_names:
        out.append(make_alias(n, out))
    return out


def strip_sql(sql: str) -> str:
    """Trim whitespace and trailing semicolons."""
    s = (sql or "").strip()
    while s.endswith(";"):
        s = s[:-1].rstrip()
    return s


def validate_sql(sql: str) -> List[str]:
    """Return a list of problems; empty list means OK to run."""
    s = strip_sql(sql)
    errs = []
    if not s:
        errs.append("SQL query is empty.")
        return errs
    if ";" in s:
        errs.append("Only a single SQL statement is allowed.")
    if _FORBIDDEN_SQL_RE.match(s):
        errs.append("Only SELECT / WITH queries are allowed.")
    elif not re.match(r"^\s*(select|with)\b", s, re.IGNORECASE):
        errs.append("Query must start with SELECT or WITH.")
    return errs


def add_limit(sql: str, limit: int) -> str:
    """Wrap a query so at most ``limit`` rows are returned (for previews)."""
    return f"SELECT * FROM ({strip_sql(sql)}) AS _vf_preview LIMIT {int(limit)}"


def snippet(kind: str, a: str = "a", b: str = "b", geom: str = "geometry",
            distance: float = 100.0, group_field: str = "field") -> str:
    """Return a ready-to-run SQL template for a quick-insert button."""
    qa, qb, qg = quote_identifier(a), quote_identifier(b), quote_identifier(geom)
    qf = quote_identifier(group_field)
    templates: Dict[str, str] = {
        "ST_Intersects": (
            f"SELECT t1.*\nFROM {qa} AS t1, {qb} AS t2\n"
            f"WHERE ST_Intersects(t1.{qg}, t2.{qg})"),
        "ST_Within": (
            f"SELECT t1.*\nFROM {qa} AS t1, {qb} AS t2\n"
            f"WHERE ST_Within(t1.{qg}, t2.{qg})"),
        "ST_Buffer": (
            f"SELECT *, ST_Buffer({qg}, {distance}) AS {quote_identifier('geom_buf')}\n"
            f"FROM {qa}"),
        "ST_Distance": (
            f"SELECT t1.*, ST_Distance(t1.{qg}, t2.{qg}) AS dist\n"
            f"FROM {qa} AS t1, {qb} AS t2\nWHERE ST_Distance(t1.{qg}, t2.{qg}) < {distance}"),
        "ST_Area": f"SELECT *, ST_Area({qg}) AS area\nFROM {qa}",
        "GROUP BY": (
            f"SELECT {qf}, COUNT(*) AS cnt, ST_Union({qg}) AS {qg}\n"
            f"FROM {qa}\nGROUP BY {qf}"),
    }
    if kind not in templates:
        raise KeyError(f"Unknown snippet '{kind}'")
    return templates[kind]


SNIPPET_KINDS = ("ST_Intersects", "ST_Within", "ST_Buffer", "ST_Distance",
                 "ST_Area", "GROUP BY")

FILTER_OPERATORS = ("=", "!=", "<", "<=", ">", ">=", "LIKE", "ILIKE",
                    "IN", "IS NULL", "IS NOT NULL")


def _parse_value(raw: str):
    raw = raw.strip()
    try:
        if re.fullmatch(r"[-+]?\d+", raw):
            return int(raw)
        if re.fullmatch(r"[-+]?\d*\.\d+([eE][-+]?\d+)?", raw):
            return float(raw)
    except ValueError:
        pass
    return raw


def build_filter(field: str, operator: str, value: str = "",
                 table_alias: str = "") -> str:
    """Build a WHERE-clause / QGIS expression fragment.

    ``build_filter("name", "LIKE", "Main%")`` -> ``"name" LIKE 'Main%'``
    ``build_filter("id", "IN", "1, 2,3")``    -> ``"id" IN (1, 2, 3)``
    """
    op = operator.upper().strip()
    if op not in FILTER_OPERATORS:
        raise ValueError(f"Unsupported operator '{operator}'")
    col = quote_identifier(field)
    if table_alias:
        col = f"{table_alias}.{col}"
    if op in ("IS NULL", "IS NOT NULL"):
        return f"{col} {op}"
    if op == "IN":
        items = [quote_literal(_parse_value(v)) for v in value.split(",") if v.strip()]
        if not items:
            raise ValueError("IN operator needs at least one value")
        return f"{col} IN ({', '.join(items)})"
    if op in ("LIKE", "ILIKE"):
        return f"{col} {op} {quote_literal(value)}"
    return f"{col} {op} {quote_literal(_parse_value(value))}"


def append_where(sql: str, condition: str) -> str:
    """Append a condition to a simple query (adds WHERE or AND).

    For complex queries (GROUP BY, ORDER BY, UNION ...) the query is wrapped
    in a sub-select so the filter is always applied correctly.
    """
    s = strip_sql(sql)
    if not s:
        return s
    low = s.lower()
    complex_kw = (" group by ", " order by ", " union ", " limit ", " having ")
    flat = " " + re.sub(r"\s+", " ", low) + " "
    if any(k in flat for k in complex_kw):
        return f"SELECT * FROM ({s}) AS _vf_filtered\nWHERE {condition}"
    if re.search(r"\bwhere\b", low):
        return f"{s}\n  AND {condition}"
    return f"{s}\nWHERE {condition}"
