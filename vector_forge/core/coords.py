"""Coordinate text → points parser (pure Python, unit-testable).

Understands, per line:

* decimal degrees      ``33.6844, 73.0479``   ``33.6844N 73.0479E``  ``-33.9 18.4``
* degrees minutes sec. ``33°41'12.5"N 73°02'45"E``   ``N33 41 12.5 E73 2 45``
* degrees minutes      ``33 41.2 N, 73 2.75 E``
* UTM with zone/band   ``43S 312345 3723456`` (MGRS band letters: C-M south,
  N-X north)
* projected X Y        when the mode is ``projected`` (CRS chosen in the UI)

Delimited text with a header row (``name,lat,lon``) is read as a table: the
X/Y columns are found by name and the other columns become attributes.
"""

import csv
import io
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

MODES = (("auto", "Auto detect (degrees / DMS / UTM)"),
         ("degrees", "Geographic degrees (decimal or DMS)"),
         ("projected", "Projected X Y in chosen CRS"))
ORDERS = (("auto", "Auto (lat, lon unless swapped)"),
          ("latlon", "Latitude, Longitude  /  Y, X"),
          ("lonlat", "Longitude, Latitude  /  X, Y"))

X_NAMES = ("lon", "long", "lng", "longitude", "x", "easting", "east", "e", "x_coord",
           "xcoord", "point_x")
Y_NAMES = ("lat", "latitude", "y", "northing", "north", "n", "y_coord", "ycoord",
           "point_y")

_UTM = re.compile(r"^\s*(\d{1,2})\s*([C-HJ-NP-Xc-hj-np-x])\s*[,;\s]\s*"
                  r"(\d{4,}(?:\.\d+)?)\s*m?\s*[,;\s]\s*(\d{4,}(?:\.\d+)?)\s*m?(.*)$")
_NUM = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_HEMI = set("NSEWnsew")


@dataclass
class ParsedRow:
    line_no: int
    text: str
    x: Optional[float] = None
    y: Optional[float] = None
    crs: str = ""                # "EPSG:4326", "EPSG:32643", "" = chosen CRS
    attrs: List[str] = field(default_factory=list)
    error: str = ""
    note: str = ""               # e.g. "swapped"

    @property
    def ok(self) -> bool:
        return not self.error


@dataclass
class ParseResult:
    columns: List[str] = field(default_factory=lambda: ["label"])
    rows: List[ParsedRow] = field(default_factory=list)

    @property
    def good(self) -> List[ParsedRow]:
        return [r for r in self.rows if r.ok]

    @property
    def bad(self) -> List[ParsedRow]:
        return [r for r in self.rows if not r.ok]

    def crs_set(self) -> set:
        return {r.crs for r in self.good}


def utm_epsg(zone: int, north: bool) -> str:
    return f"EPSG:{(32600 if north else 32700) + zone}"


def dms_to_dd(d: float, m: float = 0.0, s: float = 0.0, negative: bool = False) -> float:
    if m < 0 or m >= 60 or s < 0 or s >= 60:
        raise ValueError("minutes and seconds must be between 0 and 60")
    val = abs(d) + m / 60.0 + s / 3600.0
    return -val if (negative or d < 0 or str(d).startswith("-")) else val


def _tokens(text: str) -> List[str]:
    t = re.sub(r"(?<=\d)\s*[dD]\s*(?=\d)", " ", text)       # 33d41'
    t = re.sub(r"[°º˚′″'\"’”:]", " ", t)
    t = re.sub(r"(?<=\d)([NSEWnsew])", r" \1", t)
    t = re.sub(r"([NSEWnsew])(?=[\d+-])", r"\1 ", t)
    return [tok for tok in re.split(r"[\s,;\t|]+", t) if tok]


def _coord_from(nums: List[str], hemi: Optional[str]) -> Tuple[float, Optional[str]]:
    vals = [float(n) for n in nums]
    neg = nums[0].startswith("-")
    if hemi and hemi.upper() in "SW":
        neg = True
    if len(vals) == 1:
        v = abs(vals[0])
        return (-v if neg else v), (hemi.upper() if hemi else None)
    if len(vals) == 2:
        return dms_to_dd(vals[0], vals[1], 0, neg), (hemi.upper() if hemi else None)
    if len(vals) == 3:
        return dms_to_dd(vals[0], vals[1], vals[2], neg), (hemi.upper() if hemi else None)
    raise ValueError("too many numbers for one coordinate")


def parse_degrees(text: str) -> Tuple[List[Tuple[float, Optional[str]]], List[str]]:
    """Coordinates (value, hemisphere letter or None) + left-over label words."""
    toks = _tokens(text)
    items, label = [], []
    for t in toks:
        if _NUM.match(t):
            items.append(("n", t))
        elif t in _HEMI:
            items.append(("h", t))
        else:
            label.append(t)
    letters = [v for k, v in items if k == "h"]
    nums = [v for k, v in items if k == "n"]
    coords: List[Tuple[float, Optional[str]]] = []
    if letters:
        prefix = items and items[0][0] == "h"
        cur: List[str] = []
        hemi = None
        for k, v in items:
            if prefix:
                if k == "h":
                    if cur:
                        coords.append(_coord_from(cur, hemi))
                    hemi, cur = v, []
                else:
                    cur.append(v)
            else:
                if k == "h":
                    if not cur:
                        raise ValueError(f"'{v}' without a number")
                    coords.append(_coord_from(cur, v))
                    cur = []
                else:
                    cur.append(v)
        if cur:
            coords.append(_coord_from(cur, hemi if prefix else None))
    else:
        n = len(nums)
        if n not in (2, 4, 6):
            raise ValueError(f"found {n} number(s); expected 2 (decimal), "
                             "4 (deg min) or 6 (deg min sec)")
        half = n // 2
        coords = [_coord_from(nums[:half], None), _coord_from(nums[half:], None)]
    if len(coords) != 2:
        raise ValueError(f"found {len(coords)} coordinate(s), expected 2")
    return coords, label


def _assign_latlon(coords, order: str) -> Tuple[float, float, str]:
    """→ (lon, lat, note)."""
    (a, ha), (b, hb) = coords
    if ha or hb:
        if (ha in ("N", "S")) or (hb in ("E", "W")):
            lat, lon = a, b
        elif (ha in ("E", "W")) or (hb in ("N", "S")):
            lat, lon = b, a
        else:
            lat, lon = a, b
        note = ""
    elif order == "lonlat":
        lon, lat, note = a, b, ""
    else:
        lat, lon, note = a, b, ""
        if order == "auto" and abs(lat) > 90 >= abs(lon):
            lat, lon, note = lon, lat, "swapped"
    if abs(lat) > 90 or abs(lon) > 180:
        raise ValueError("outside the valid degree range (lat ±90, lon ±180). "
                         "Use the 'Projected' mode for meters")
    return lon, lat, note


def parse_line(text: str, line_no: int = 1, mode: str = "auto",
               order: str = "auto") -> ParsedRow:
    row = ParsedRow(line_no, text)
    try:
        if mode == "projected":
            toks = [t for t in re.split(r"[\s,;\t|]+", text.strip()) if t]
            nums = [t for t in toks if _NUM.match(t)]
            row.attrs = [" ".join(t for t in toks if not _NUM.match(t))]
            if len(nums) < 2:
                raise ValueError("expected two numbers (X Y)")
            a, b = float(nums[0]), float(nums[1])
            row.x, row.y = (b, a) if order == "latlon" else (a, b)
            return row
        if mode == "auto":
            m = _UTM.match(text)
            if m:
                zone, band = int(m.group(1)), m.group(2).upper()
                if not 1 <= zone <= 60:
                    raise ValueError("UTM zone must be 1-60")
                row.x, row.y = float(m.group(3)), float(m.group(4))
                row.crs = utm_epsg(zone, band >= "N")
                row.attrs = [m.group(5).strip(" ,;\t")]
                return row
        coords, label = parse_degrees(text)
        row.x, row.y, row.note = _assign_latlon(coords, order)
        row.crs = "EPSG:4326"
        row.attrs = [" ".join(label)]
    except (ValueError, IndexError) as exc:
        row.error = str(exc)
    return row


def parse_single(text: str) -> float:
    """One coordinate value (decimal or DMS, with optional hemisphere)."""
    toks = _tokens(str(text))
    nums = [t for t in toks if _NUM.match(t)]
    hemi = next((t for t in toks if t in _HEMI), None)
    if not nums:
        raise ValueError(f"no number in {text!r}")
    return _coord_from(nums, hemi)[0]


def _sniff_table(lines: List[str]):
    first = lines[0]
    for delim in ("\t", ";", "|", ","):
        if delim in first:
            cols = next(csv.reader([first], delimiter=delim))
            low = [c.strip().lower() for c in cols]
            xi = next((i for i, c in enumerate(low) if c in X_NAMES), None)
            yi = next((i for i, c in enumerate(low) if c in Y_NAMES), None)
            if xi is not None and yi is not None and xi != yi:
                return delim, [c.strip() for c in cols], xi, yi
    return None


def parse_text(text: str, mode: str = "auto", order: str = "auto") -> ParseResult:
    lines = [ln for ln in (text or "").splitlines()]
    numbered = [(i + 1, ln) for i, ln in enumerate(lines) if ln.strip()
                and not ln.lstrip().startswith("#")]
    res = ParseResult()
    if not numbered:
        return res
    table = _sniff_table([numbered[0][1]])
    if table:
        delim, cols, xi, yi = table
        res.columns = [c for i, c in enumerate(cols) if i not in (xi, yi)] or ["label"]
        reader = csv.reader(io.StringIO("\n".join(ln for _n, ln in numbered[1:])),
                            delimiter=delim)
        for (no, ln), vals in zip(numbered[1:], reader):
            row = ParsedRow(no, ln)
            try:
                if len(vals) <= max(xi, yi):
                    raise ValueError("missing X/Y column")
                if mode == "projected":
                    row.x, row.y = float(vals[xi]), float(vals[yi])
                else:
                    row.x, row.y = parse_single(vals[xi]), parse_single(vals[yi])
                    if abs(row.y) > 90 or abs(row.x) > 180:
                        if mode == "auto" and abs(row.x) <= 90 < abs(row.y) <= 180:
                            row.x, row.y, row.note = row.y, row.x, "swapped"
                        else:
                            raise ValueError("outside the degree range; use 'Projected'")
                    row.crs = "EPSG:4326"
                row.attrs = [v for i, v in enumerate(vals) if i not in (xi, yi)]
            except ValueError as exc:
                row.error = str(exc)
            res.rows.append(row)
        return res
    for no, ln in numbered:
        res.rows.append(parse_line(ln, no, mode, order))
    return res
