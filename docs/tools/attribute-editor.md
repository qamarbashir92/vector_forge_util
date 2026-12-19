# Attribute Editor

[← User guide](../README.md) · Group: **Edit**

Change the structure of a layer's attribute table, and edit values in bulk, in one run.

**Use it when** you need to clean up fields before sharing data: rename, delete, change types, fill blanks, fix text, add IDs, or add areas and coordinates.

## Steps

1. Pick the layer.
2. In the **Fields** grid:
   - edit a field's **name**, **type**, **length** or **precision**;
   - tick **Delete** to remove a field;
   - select a field and use **↑ ↓** to move it.
3. Optionally build a list of **value operations**: choose one under **Value operation**, fill in its settings and press **+ Queue operation**. Queued operations run from top to bottom.
4. Choose the **Mode**:
   - **Write a new layer** (safe): the result goes to the output.
   - **Edit layer in place**: changes the source layer, after asking you. The layer must not be in edit mode.
5. Press **Apply**.

> Renaming, retyping, reordering and deleting fields always write a new layer, whatever the mode.

## Value operations

| Operation | What it does |
| --------- | ------------ |
| Fill NULL values | Puts a value into empty cells. *Also fill empty / blank text* also fills `""` and spaces. |
| Find & replace | Replaces text. Options: **Regular expression**, **Match case**. |
| Trim spaces | Removes spaces at the start and end. *Also collapse double spaces inside*. |
| Change case | UPPER, lower or Title case. |
| Auto ID / numbering | Numbers features from **Start at** by **Step**. |
| Add area / length / perimeter | **Ellipsoidal** (true size on the earth) or **Planar** (in the layer's CRS), in m², ha, km², acres, m, km, ft, mi and more. |
| Add X / Y of centroid | The centroid's coordinates in the layer's CRS, or as longitude / latitude (WGS 84). |

Target fields that don't exist yet are created for you.

## Tips

- Use *Ellipsoidal* for real-world areas when the layer is in degrees.
- Hover over a renamed field to see its original name.
