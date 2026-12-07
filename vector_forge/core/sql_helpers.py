"""Pure-Python helpers for SQL on QGIS Virtual Layers (SpatiaLite dialect).
No QGIS imports: unit-testable."""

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


def strip_comments(sql: str) -> str:
    """Remove ``-- line`` and ``/* block */`` comments, ignoring comment
    markers inside quoted strings/identifiers."""
    out, i, n = [], 0, len(sql or "")
    quote = None
    while i < n:
        ch = sql[i]
        if quote:
            out.append(ch)
            if ch == quote:
                if i + 1 < n and sql[i + 1] == quote:  # escaped '' or ""
                    out.append(sql[i + 1])
                    i += 1
                else:
                    quote = None
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j < 0 else j
            continue
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
            continue
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def strip_sql(sql: str) -> str:
    """Remove comments, surrounding whitespace and trailing semicolons."""
    s = strip_comments(sql or "").strip()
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
        errs.append("The editor contains more than one statement. "
                    "Select the query you want to run and try again.")
    if _FORBIDDEN_SQL_RE.match(s):
        errs.append("Only SELECT / WITH queries are allowed.")
    elif not re.match(r"^\s*(select|with)\b", s, re.IGNORECASE):
        errs.append("Query must start with SELECT or WITH.")
    return errs


def add_limit(sql: str, limit: int) -> str:
    """Wrap a query so at most ``limit`` rows are returned (for previews).

    ``sql`` is the user's own query from the SQL editor, already checked by
    validate_sql() (single SELECT/WITH statement) and run only against the
    user's layers in a local QGIS virtual layer. ``limit`` is forced to int.
    """
    return f"SELECT * FROM ({strip_sql(sql)}) AS _vf_preview LIMIT {int(limit)}"  # nosec B608


def snippet(kind: str, a: str = "a", b: str = "b", geom: str = "geometry",
            distance: float = 100.0, group_field: str = "field") -> str:
    """Return a ready-to-run SQL template for a quick-insert button.

    The text is inserted into the SQL editor for the user to review and edit;
    it is never executed automatically. Every name goes through
    quote_identifier() and ``distance`` is forced to a number, so the
    string formatting below (flagged by Bandit B608) cannot inject SQL.
    """
    distance = float(distance)
    qa, qb, qg = quote_identifier(a), quote_identifier(b), quote_identifier(geom)
    qf = quote_identifier(group_field)
    templates: Dict[str, str] = {
        "ST_Intersects": (
            f"SELECT t1.*\nFROM {qa} AS t1, {qb} AS t2\n"  # nosec B608
            f"WHERE ST_Intersects(t1.{qg}, t2.{qg})"),
        "ST_Within": (
            f"SELECT t1.*\nFROM {qa} AS t1, {qb} AS t2\n"  # nosec B608
            f"WHERE ST_Within(t1.{qg}, t2.{qg})"),
        "ST_Buffer": (
            f"SELECT *, ST_Buffer({qg}, {distance}) AS {quote_identifier('geom_buf')}\n"  # nosec B608
            f"FROM {qa}"),
        "ST_Distance": (
            f"SELECT t1.*, ST_Distance(t1.{qg}, t2.{qg}) AS dist\n"  # nosec B608
            f"FROM {qa} AS t1, {qb} AS t2\nWHERE ST_Distance(t1.{qg}, t2.{qg}) < {distance}"),
        "ST_Area": f"SELECT *, ST_Area({qg}) AS area\nFROM {qa}",  # nosec B608
        "GROUP BY": (
            f"SELECT {qf}, COUNT(*) AS cnt, ST_Union({qg}) AS {qg}\n"  # nosec B608
            f"FROM {qa}\nGROUP BY {qf}"),
    }
    if kind not in templates:
        raise KeyError(f"Unknown snippet '{kind}'")
    return templates[kind]


SNIPPET_KINDS = ("ST_Intersects", "ST_Within", "ST_Buffer", "ST_Distance",
                 "ST_Area", "GROUP BY")


# Words coloured as keywords in the SQL editor.
SQL_KEYWORDS = (
    "SELECT", "FROM", "WHERE", "AND", "OR", "NOT", "IN", "IS", "NULL", "AS",
    "JOIN", "INNER", "LEFT", "RIGHT", "FULL", "OUTER", "CROSS", "ON", "USING",
    "GROUP", "BY", "ORDER", "HAVING", "LIMIT", "OFFSET", "DISTINCT", "ALL",
    "UNION", "INTERSECT", "EXCEPT", "WITH", "CASE", "WHEN", "THEN", "ELSE",
    "END", "LIKE", "GLOB", "BETWEEN", "EXISTS", "ASC", "DESC", "CAST",
    "TRUE", "FALSE", "RECURSIVE", "ESCAPE", "COLLATE", "NATURAL",
)


def toggle_sql_comment(lines):
    """Comment out ``lines`` with ``-- `` or, if every non-blank line is already
    commented, remove the comment marks. Indentation is kept."""
    body = [ln for ln in lines if ln.strip()]
    if body and all(ln.lstrip().startswith("--") for ln in body):
        out = []
        for ln in lines:
            stripped = ln.lstrip()
            if stripped.startswith("--"):
                indent = ln[:len(ln) - len(stripped)]
                rest = stripped[2:]
                out.append(indent + (rest[1:] if rest.startswith(" ") else rest))
            else:
                out.append(ln)
        return out
    if not body:
        return ["-- " + ln for ln in lines]
    indent = min(len(ln) - len(ln.lstrip()) for ln in body)
    return [ln[:indent] + "-- " + ln[indent:] if ln.strip() else ln for ln in lines]
