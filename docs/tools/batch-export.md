# Batch Export

[← User guide](../README.md) · Group: **Export**

Export several layers in one go: all into one GeoPackage, or one file per layer in any common format.

**Use it when** you need to deliver a set of layers, convert formats, or back up a project's data.

## Steps

1. In **Layers**, tick the layers to export.
2. Choose the **Format**: GeoPackage, ESRI Shapefile, GeoJSON, FlatGeobuf, KML, CSV (geometry as WKT), CSV (attributes only), GML or Excel (XLSX).
3. Choose the **Mode**:
   - **All layers into one file**: one GeoPackage with a table per layer. Choose the **File**.
   - **One file per layer**: choose the **Folder** and the **File name** pattern. `{layer}` is replaced by each layer's name.
4. Optional:
   - **Reproject to** a **CRS**, for example EPSG:4326 for web maps or KML.
   - **Selected features only (layers with a selection)**: layers with a selection export only the selected features.
5. Press **Export**.

## Tips

- If files already exist, VectorForge asks before it overwrites them.
- Shapefile limits field names to 10 characters and doesn't support mixed geometry. Prefer GeoPackage when you can.
- *CSV (geometry as WKT)* keeps the shapes as text. *CSV (attributes only)* and Excel keep only the table.
