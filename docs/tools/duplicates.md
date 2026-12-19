# Duplicates

[← User guide](../README.md) · Group: **Quality**

Find features that repeat, by their attribute values, their geometry, or both. Then keep one of each and remove the extra copies.

**Use it when** the same feature was digitised or imported twice.

## Steps

1. Pick the layer.
2. In **Compare these fields**, tick the fields that must be equal. Leave all unticked to compare by geometry only.
3. Choose **Geometry**:
   - *Don't compare geometry*
   - *Identical geometry*
   - *Same geometry within tolerance*: geometries closer than **Tolerance** (layer units) count as the same.
4. Press **Find duplicates**. Each group of repeated features is listed. Double-click a group to zoom to it.
5. Choose which copy to **Keep**:
   - *Keep first* (lowest feature id) / *Keep last* (highest feature id)
   - *Keep largest* (area or length)
   - *Keep the one with most filled attributes*
6. Decide what to do with the extra copies:
   - **Select extra copies**: selects them on the map so you can check them.
   - **Delete extras from layer**: deletes them **from the source layer**, after asking you.
   - **Export unique**: writes a new layer without the duplicates, to the **Layer without duplicates** output.

## Options

| Option | Meaning |
| ------ | ------- |
| Ignore case and extra spaces in text | `"Main St "` and `"main st"` count as equal. |

## Tips

- *Delete extras from layer* changes your data. Use **Export unique** if you want to keep the original.
- Your map selection is restored after the search.
