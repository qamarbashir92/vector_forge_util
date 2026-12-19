# SQL

[← User guide](../README.md) · Group: **Merge & Query**

Query your layers with SQL, including spatial functions, and save the result as a new layer. Queries run on a QGIS *virtual layer*, which uses SpatiaLite SQL.

**Use it when** you want to filter, join, group or measure layers in one statement, for example "total value per land use" or "wells inside parcels".

## Steps

1. In **Layers**, tick the layers you want to query. Each one gets a table name (alias) such as `roads_2024`. Double-click a layer to insert its alias in the editor.
2. Write **one** `SELECT` (or `WITH ... SELECT`) query. The geometry column of every layer is called `geometry`.
3. Press **▶ Run** (`Ctrl+Enter` or `F5`) to count the rows and preview a sample.
4. Choose an output file and press **Run & Export** to save the result.

## Examples

```sql
-- total value per land use
SELECT land_use, COUNT(*) AS n, SUM(value) AS total
FROM parcels
GROUP BY land_use

-- wells inside parcels, with the parcel id
SELECT w.*, p.parcel_id
FROM wells AS w
JOIN parcels AS p ON ST_Within(w.geometry, p.geometry)

-- area of each parcel (layer units)
SELECT parcel_id, ST_Area(geometry) AS area, geometry
FROM parcels
```

Include the `geometry` column in the output if you want a map layer. Without it, the result is a table.

## The editor

| Button / key | What it does |
| ------------ | ------------ |
| **Insert:** buttons | Add templates for `ST_Intersects`, `ST_Within`, `ST_Buffer`, `ST_Distance`, `ST_Area` and `GROUP BY`. |
| **▶ Run** · `Ctrl+Enter` · `F5` | Preview the query. |
| **↶ / ↷** | Undo and redo. |
| **--** · `Ctrl+/` | Comment or uncomment the current or selected lines. |
| **Copy** / **Clear** | Copy the query to the clipboard, or empty the editor (`Ctrl+Z` brings it back). |
| **A− / A+** · `Ctrl+-` / `Ctrl++` | Smaller or larger font. |

## Running part of the editor

If nothing is selected, the whole editor runs. If you select text, only the selection runs. The line under the editor says which one will run. This lets you keep several queries in the editor and run one at a time.

## Tips

- Comments (`--` and `/* */`) are ignored.
- Only one statement can run at a time. If the editor holds several, select the one you want.
- Layer names with spaces or special characters get a safe alias. Use the alias shown in the list.
