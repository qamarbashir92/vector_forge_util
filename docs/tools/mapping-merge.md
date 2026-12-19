# Mapping & Merge

[← User guide](../README.md) · Group: **Merge & Query**

Merge two layers into one, even when their field names differ. VectorForge pairs the columns for you, and you can adjust the pairing before you merge.

**Use it when** you have the same kind of data from two sources, for example parcels from two surveys whose fields are called `owner` and `OWNER`.

## Steps

1. Pick the **Primary Layer** and the **2nd Layer**. Both must have the same geometry type (for example both polygons). **Swap** exchanges them.
2. Look at the **CRS check** line:
   - ✔ **Same CRS**: nothing to do.
   - ⚠ **CRSs differ**: tick **Reproject 2nd layer to primary CRS**. If you forget, VectorForge asks before it merges.
   - ✖ **No valid CRS**: set the CRS in *Layer Properties* first. The merge is blocked until you do.
3. Review the **Field mapping** table. Each primary column is listed next to the matching 2nd-layer column. Matching tries the exact name, then the name ignoring case, then the name ignoring `_`, spaces and case.
   - Change the 2nd-layer column in the dropdown if the match is wrong.
   - Choose `<None>` to leave that column empty (NULL) for features from the 2nd layer.
   - Edit **Output Field Name** to rename the column in the result.
   - Untick **Include** to leave a column out.
4. Choose the output file (`.gpkg`, `.shp` or `.geojson`).
5. Press **Merge & Export**.

## Options

| Option | Meaning |
| ------ | ------- |
| Reproject 2nd layer to primary CRS | Reprojects the 2nd layer so both layers line up. Needed when the CRSs differ. |
| Keep source info fields ('layer', 'path') | Keeps two extra fields that say which layer and file each feature came from. |

## Result

One layer with the primary layer's columns (as you mapped them) and all features of both layers.

## Checks before merging

The merge doesn't start until these are fixed:

- the two layers are the same layer, empty, or not valid
- the geometry types differ
- a CRS is missing, or the CRSs differ and reprojection isn't ticked
- two output fields have the same name, or a name is empty
- a field name is longer than 10 characters and the output is a Shapefile
- the output file is missing, not writable, or open in the project

## How it works

The merge runs in the background as a chain of QGIS Processing tools: `native:refactorfields` (primary layer) → `native:refactorfields` (2nd layer, NULL for `<None>`) → `native:reprojectlayer` (only if the CRSs differ and you allowed it) → `native:mergevectorlayers` → `native:deletecolumn` (removes the `layer`/`path` fields unless you keep them).

## Tips

- Save to GeoPackage to avoid Shapefile's 10-character field name limit.
- To merge more than two layers, merge two, then merge the result with the next layer. Or use **Data Tools ★ → Merge vector layers** when the fields already match.
