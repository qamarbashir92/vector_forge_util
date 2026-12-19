# Health Check

[← User guide](../README.md) · Group: **Quality**

Scan a layer for common data problems and fix them in one click. Fixes always write a **new** layer, so your source layer is never changed.

**Use it when** you receive new data, before an analysis, or when a Processing tool fails with "invalid geometry".

## Steps

1. Pick the layer. Optionally choose a **Unique key field** to also check that field for repeated values.
2. In **Checks**, untick anything you don't need.
3. Press **Scan**.
4. Read the result table. For each problem:
   - select the row and press **Select problem features** to select them on the map, or **Zoom to** (double-clicking the row works too);
   - press the row's own button (**Fix**, **Remove**, **Make multi**, **Drop**) to fix only that problem.
5. Or press **Fix all** to fix everything at once.

## Checks

| Check | Finds | Fix |
| ----- | ----- | --- |
| Invalid geometry | Self-intersections, bad rings and so on, with the reason | **Fix**: repairs the geometries |
| Null / empty | Features without a geometry | **Remove**: deletes those features |
| Duplicate geometry | Features with exactly the same shape | **Remove**: keeps one of each |
| Single / multi | A mix of single-part and multi-part geometries (and Z/M) | **Make multi**: makes all multi-part |
| CRS sanity | No CRS, or coordinates that don't fit the CRS (degrees in a projected CRS or the opposite) | Information only. Set or fix the CRS in Layer Properties |
| Empty fields | Fields that are NULL in every feature | **Drop**: deletes those fields |
| Unique key field | Values used more than once | Information only |

**Fix all** applies the fixes in a safe order: fix geometries → remove empty → remove duplicates → make multi → drop empty fields.

## Output

The footer's **Fixed layer** is where fixes are written. Leave it empty for a temporary layer.

**Export report...** saves the result table as a CSV file.

## Tips

- Run Health Check before Topology, Spatial Join or Dissolve. Invalid geometries cause many of those tools to fail.
- Tick **Selected features only** to check just part of a layer.
