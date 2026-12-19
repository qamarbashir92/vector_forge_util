# Statistics

[← User guide](../README.md) · Group: **Analyze**

Get summary statistics for a layer's fields, or a group-by table, and copy or export them.

## Steps

1. Pick the layer.
2. In **Fields**, tick the fields to summarise.
3. Optional: choose a **Group by** field and tick the **Group statistics** you want.
4. Press **Calculate**.
5. **Copy** puts the table on the clipboard (paste it into Excel or an email). **Export CSV / Excel...** saves it to a file.

## Without Group by

One row per field with: count, filled, NULL, unique, min, max, mean, sum, std dev, median and the most common text value.

## With Group by

One row per value of the group field. For each ticked field you get the statistics you chose: sum, mean, min, max, median, stddev, unique and filled. The columns are named like `<field>_sum` and `<field>_mean`.

*Example:* group parcels by `land_use` and tick `value` and `sum` to get the total value per land use.

## Tips

- Tick **Selected features only** for statistics of your selection only.
- Numbers such as mean and sum apply to numeric fields. Text fields get counts and the most common value.
