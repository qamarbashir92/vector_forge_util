# Compare Layers

[← User guide](../README.md) · Group: **Quality**

Compare an old and a new version of a layer by an ID field, and list what was **added**, **deleted** and **changed**.

**Use it when** you receive an updated dataset and want to know exactly what changed.

## Steps

1. Pick the **Old layer** and the **New layer**.
2. Pick the **ID field** that both versions share, such as `parcel_id`.
3. Choose what to compare:
   - **Attributes (fields in both layers)**: tick the fields to compare.
   - **Geometry, tolerance**: tick it to compare shapes too. Geometries that moved less than the tolerance (layer units) count as unchanged.
4. Press **Compare**.
5. Use **Show** to filter the result: *Added, deleted and changed*, *Added*, *Deleted*, *Changed* or *Everything*.

## Result

- **Added**: IDs only in the new layer.
- **Deleted**: IDs only in the old layer.
- **Changed**: attribute changes are shown as `field: old → new`. Geometry changes show how far the shape moved and the change in area or length.
- Duplicate IDs in either layer are reported, because the comparison needs one feature per ID.

Tick **Add a diff layer (change_type field) to the map** to get a layer you can style by `change_type`.

## Tips

- Pick an ID field that never changes between versions.
- A small geometry tolerance avoids reporting tiny moves caused by rounding.
