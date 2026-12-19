# Topology

[← User guide](../README.md) · Group: **Quality**

Find topology errors: gaps and overlaps between polygons, and loose line ends.

**Use it when** polygons should tile without gaps (parcels, districts) or lines should connect (roads, pipes).

## Steps

1. Pick a polygon or line layer.
2. In **Find**, tick the checks:
   - **Overlaps** (polygons): areas covered by more than one polygon.
   - **Gaps** (polygons): empty spaces between polygons.
   - **Dangles / undershoots** (lines): line ends that don't connect to anything.
3. Set the tolerances (see below).
4. Press **Check topology**.
5. The **Errors** list shows each error. Double-click one, or press **Zoom to error**, to zoom to it and flash it on the map. **Select features** selects the features involved.

The errors are also added to the map as an error layer.

## Options

| Option | Meaning |
| ------ | ------- |
| Tolerance | Ignore overlaps and gaps smaller than this area, and treat line ends closer than this distance as connected. |
| Max gap area | Gaps larger than this are ignored, so real holes such as lakes aren't reported. 0 = report all. |
| Undershoot search distance | A dangle closer than this to another line is reported as an **undershoot**, which is probably meant to connect. |

All values are in the layer's units.

## Tips

- A **dangle** is a free line end. Some are correct, such as dead-end roads. An **undershoot** is a line that stops just short of another line, which is usually a digitising error.
- Fix invalid geometries first with [Health Check](health-check.md).
