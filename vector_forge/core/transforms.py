"""Processing Toolbox search index (pure Python, unit-testable).

The Data Tools tab lets the user search the vector algorithms of the QGIS
Processing Toolbox and opens the chosen tool's own QGIS dialog inside the
plugin. This module ranks tools for a search string; the QGIS side only
builds ``ToolEntry`` objects from the processing registry.
"""

from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence, Tuple

# Default favourites (shortcut buttons above the search box).
QUICK_TOOLS: Tuple[Tuple[str, str], ...] = (
    ("Reproject Layer", "native:reprojectlayer"),
    ("Buffer", "native:buffer"),
    ("Dissolve", "native:dissolve"),
    ("Fix Geometries", "native:fixgeometries"),
    ("Clip", "native:clip"),
)



def favourite_ids(saved) -> List[str]:
    """Favourite tool ids from settings; the default quick tools when unset."""
    if saved is None:
        return [alg for _name, alg in QUICK_TOOLS]
    out = []
    for a in saved if isinstance(saved, (list, tuple)) else []:
        if isinstance(a, str) and a and a not in out:
            out.append(a)
    return out


# Processing parameter type names (QgsProcessingParameterDefinition.type()).
VECTOR_PARAM_TYPES = frozenset({"source", "vector", "sink", "vectorDestination"})
NON_VECTOR_PARAM_TYPES = frozenset({
    "raster", "rasterDestination", "band", "rastercalcexpression",
    "mesh", "meshdatasetgroups", "meshdatasettime",
    "pointcloud", "pointCloudDestination", "pointcloudattribute",
    "vectortiledestination", "vectorTileDestination", "tindestination",
    "alignrasterlayers", "rasteroptions",
})
# QgsProcessing.SourceType values used by "multilayer" parameters.
VECTOR_LAYER_TYPES = frozenset({-1, 0, 1, 2, 5})   # any geometry, point, line, polygon, table
NON_VECTOR_LAYER_TYPES = frozenset({3, 6, 8, 10})  # raster, mesh, point cloud, vector tile


def is_vector_tool(params: Iterable[Tuple[str, Optional[int]]]) -> bool:
    """True if an algorithm works on vector data only.

    ``params`` holds ``(type_name, layer_type)`` per parameter; ``layer_type``
    is the source type of a "multilayer" parameter, else ``None``. A tool must
    read or write at least one vector layer and touch no raster, mesh or
    point cloud data (so Rasterize, Polygonize, Zonal statistics are out)."""
    has_vector = False
    for type_name, layer_type in params:
        if type_name in NON_VECTOR_PARAM_TYPES:
            return False
        if type_name in VECTOR_PARAM_TYPES:
            has_vector = True
        elif type_name == "multilayer":
            if layer_type in NON_VECTOR_LAYER_TYPES:
                return False
            if layer_type in VECTOR_LAYER_TYPES:
                has_vector = True
    return has_vector


@dataclass
class ToolEntry:
    alg_id: str
    name: str
    group: str = ""
    provider: str = ""
    tags: Sequence[str] = field(default_factory=tuple)

    @property
    def label(self) -> str:
        """Unique, human-readable text used in the dropdown."""
        where = f"{self.provider}: {self.group}" if self.group else self.provider
        return f"{self.name}  —  {where}  [{self.alg_id}]"

    def haystack(self) -> str:
        return " ".join([self.name, self.alg_id, self.group, self.provider,
                         " ".join(self.tags)]).lower()


def _score(q: str, e: ToolEntry) -> int:
    """Lower is better; -1 = no match."""
    name = e.name.lower()
    tokens = q.split()
    hay = e.haystack()
    if not all(t in hay for t in tokens):
        return -1
    if name == q or e.alg_id.lower() == q:
        return 0
    if name.startswith(q):
        return 1
    if any(w.startswith(q) for w in name.replace("-", " ").replace("(", " ").split()):
        return 2
    if q in name:
        return 3
    if all(t in name for t in tokens):
        return 4
    if q in e.alg_id.lower():
        return 5
    return 6  # matched via group / provider / tags


def rank_tools(query: str, entries: Iterable[ToolEntry], limit: int = 200) -> List[ToolEntry]:
    """Entries matching every word of ``query``, best matches first.
    An empty query returns all entries sorted by name."""
    q = " ".join((query or "").lower().split())
    entries = list(entries)
    if not q:
        return sorted(entries, key=lambda e: (e.name.lower(), e.alg_id))[:limit]
    scored = [(s, e) for e in entries for s in [_score(q, e)] if s >= 0]
    scored.sort(key=lambda se: (se[0], se[1].name.lower(), se[1].alg_id))
    return [e for _s, e in scored[:limit]]
