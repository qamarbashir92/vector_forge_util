# Split by Attribute

[← User guide](../README.md) · Group: **Export**

Write one file per unique value of a field, for example one file per district or per land use.

## Steps

1. Pick the layer and the field in **Split by field**.
2. Press **Load values**. Each unique value is listed with its feature count.
3. Untick the values you don't need.
4. In **Output**, choose the **Format**, the **Folder** and the **File name** pattern.
5. Press **Split**.

## File name placeholders

| Placeholder | Replaced by |
| ----------- | ----------- |
| `{layer}` | The layer's name |
| `{field}` | The field's name |
| `{value}` | The value, for example `Commercial` |
| `{n}` | A running number: 1, 2, 3... |

Example: `{layer}_{value}` → `parcels_Commercial.gpkg`, `parcels_Residential.gpkg`...

## Tips

- Characters that aren't allowed in file names are replaced automatically.
- Tick **Selected features only** to split only the selected features.
