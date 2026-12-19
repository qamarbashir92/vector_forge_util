# VectorForge user guide

VectorForge is a QGIS plugin that puts everyday vector tasks in one window. This guide explains how to use each tool.

**New to VectorForge?** Start with [Getting started](getting-started.md).

## Tools

| Group | Tool | What it does |
| ----- | ---- | ------------ |
| Merge & Query | [Mapping & Merge](tools/mapping-merge.md) | Merge two layers whose field names differ, with automatic field matching |
| | [SQL](tools/sql.md) | Query layers with SQL (SpatiaLite virtual layers) and export the result |
| | [Table Join](tools/table-join.md) | Join a CSV, Excel or other table to a layer by a key, with a match report |
| | [Spatial Join](tools/spatial-join.md) | Take attributes, summaries or nearest features from another layer by location |
| Quality | [Health Check](tools/health-check.md) | Find and fix invalid, empty or duplicate geometries, CRS problems and empty fields |
| | [Duplicates](tools/duplicates.md) | Find repeated features by attributes and/or geometry and remove the extras |
| | [Topology](tools/topology.md) | Find gaps and overlaps between polygons, and dangles and undershoots in lines |
| | [Compare Layers](tools/compare-layers.md) | List added, deleted and changed features between two versions of a layer |
| Edit | [Attribute Editor](tools/attribute-editor.md) | Rename, retype, reorder or delete fields, and edit values in bulk |
| | [Simplify](tools/simplify.md) | Reduce vertices with a live preview |
| | [Coords → Points](tools/coords-to-points.md) | Turn pasted coordinates (decimal, DMS, UTM, X Y) into points |
| Export | [Batch Export](tools/batch-export.md) | Export many layers at once, to one GeoPackage or one file per layer |
| | [Split by Attribute](tools/split-by-attribute.md) | Write one file per unique value of a field |
| Analyze | [Statistics](tools/statistics.md) | Field statistics and group-by tables, exported to CSV or Excel |
| Automate | [Workflows](tools/workflows.md) | Chain steps into a saved workflow and run it on many layers |
| | [Data Tools ★](tools/data-tools.md) | Search and run any vector tool from the QGIS Processing Toolbox |
| | [History & Log](tools/history-log.md) | See past runs and logs, and clean temporary files |

## More

- [Getting started](getting-started.md): install the plugin, open it, and learn the window.
- [FAQ and troubleshooting](faq.md): common messages and how to fix them.
- [Report a problem](https://github.com/qamarbashir92/vector_forge_util/issues): open an issue on GitHub.

## Help inside the plugin

You don't have to leave QGIS to get help:

- Each tool has a **How to use this tool** panel above it with the main steps. It's collapsed by default: click the title to open or close it.
- Hover the mouse over an option to see a tooltip.
- **? Help** in the top bar opens the guide page for the current tool. Its arrow menu has *Getting started*, the full guide, the FAQ and *Report a problem*.
- **Vector → VectorForge → User guide** opens this guide from the QGIS menu.
