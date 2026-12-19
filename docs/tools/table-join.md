# Table Join

[← User guide](../README.md) · Group: **Merge & Query**

Add the columns of a table (CSV, Excel or any layer) to a layer, by a key that both share. A match report tells you how well the keys match before you join.

**Use it when** you have attributes in a spreadsheet, for example zone names in `zones.csv`, and want them on your map layer.

## Steps

1. Pick the **Layer** and its **Layer key** field.
2. Pick the **Table** and its **Table key** field. If the table isn't loaded yet, press **Add file...** to load a CSV, TXT, TSV, Excel (XLSX/XLS), ODS, DBF, GeoPackage or SQLite file.
3. Press **Check** to compare the keys and read the **Match report**.
4. In **Table fields to add**, tick the columns you want.
5. Choose an output (or leave it empty for a temporary layer) and press **Join**.

## Match report

| Line | Meaning |
| ---- | ------- |
| Matched | Layer features that found a table row. |
| Layer features without a match | Their new columns will be empty, or they're dropped if you tick that option. |
| Unused table keys | Table rows no feature uses. |
| Duplicate table keys | A key appears more than once in the table. Only the first row is joined. |
| Empty keys | Features or rows with an empty key. |
| Different key types | For example text in the layer and numbers in the table. *Normalize keys* usually handles this. |

Press **Show unmatched keys** to list the keys that didn't match.

## Options

| Option | Meaning |
| ------ | ------- |
| Normalize keys | On by default. Trims spaces, ignores case and leading zeros, and reads `12.0` as `12`. So `"007"` matches `7`, and `"ABC "` matches `"abc"`. |
| Field prefix | Added in front of every joined column name, for example `t_`, to avoid clashes with the layer's fields. |
| Drop layer features without a match | Leaves unmatched features out of the result. |

## Tips

- If you press **Join** without **Check**, the check runs first.
- Look at the report before you join. Many unmatched keys usually mean the wrong key field.
