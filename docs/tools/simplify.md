# Simplify

[← User guide](../README.md) · Group: **Edit**

Reduce the number of vertices of lines or polygons, and see the effect before you write anything.

**Use it when** a layer is too detailed for the web, for a small-scale map, or for fast processing.

## Steps

1. Pick a line or polygon layer.
2. Choose a **Method**:
   - **Distance (Douglas-Peucker)**: the classic method. Removes vertices that lie close to the simplified line.
   - **Snap to grid**: moves vertices onto a grid of the tolerance size.
   - **Area (Visvalingam)**: removes the vertices that matter least to the shape first. The result is smoother.
3. Move the **Tolerance** slider, or type a value. The **Preview** shows:
   - the vertex count, before → after;
   - how much the total area or length changes;
   - a warning when features would collapse (disappear).
4. Press **Simplify** to write the result.

## Tips

- Start small and increase the tolerance until the vertex count drops enough without changing the shapes too much.
- The tolerance is in the layer's units, so degrees in EPSG:4326. Reproject first if you want to think in metres.
- Simplifying polygons one by one can create small gaps or overlaps between neighbours. Check the result with [Topology](topology.md).
