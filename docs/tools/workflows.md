# Workflows

[← User guide](../README.md) · Group: **Automate**

Chain processing steps into a **workflow**, save it, and run it on many layers at once. Each step uses the result of the previous one.

**Use it when** you repeat the same steps often, for example "fix geometries → reproject to UTM → clip to study area → keep only some fields".

## Build a workflow

1. Press **+ Add step** and choose a step. Repeat for each step.
2. Select a step in the list to edit its settings in **Step settings**.
3. Use **↑ ↓** to change the order, and **✕ Remove** to delete a step.

### Available steps

| Step | What it does |
| ---- | ------------ |
| Fix geometries | Repairs invalid geometries |
| Reproject | Changes the CRS |
| Clip by layer | Keeps only what is inside another layer |
| Filter by expression | Keeps features that match a QGIS expression |
| Buffer | Grows or shrinks features by a distance |
| Dissolve | Merges features, optionally by field |
| Simplify | Reduces vertices |
| Multipart to single parts / Promote to multipart | Splits or combines parts |
| Delete duplicate geometries | Removes repeated shapes |
| Drop Z / M values | Makes geometries 2D |
| Delete fields / Keep only fields | Removes columns |
| Field calculator | Adds or updates a field with an expression |
| Any Processing tool (advanced) | Any tool by its algorithm id (for example `native:centroids`) plus JSON parameters. INPUT and OUTPUT are filled in for you. |

## Save and share

The bar at the top manages saved workflows:

| Button | What it does |
| ------ | ------------ |
| **Saved** dropdown | Opens a saved workflow. |
| **New** | Starts an empty workflow. |
| **Save** / **Save as...** | Stores the workflow in VectorForge. |
| **Delete** | Removes the saved workflow. |
| **Import...** / **Export...** | Loads or saves workflows as a JSON file, to share them with colleagues. |

## Run a workflow

1. In **Run on layers**, tick one or more layers. Optionally tick **Selected features only**.
2. In **Output**, choose the **Format**, **Folder** and **File name** pattern (`{layer}`, `{workflow}`).
3. Press **Run workflow**. Each layer goes through all the steps and is saved to its own file.

## Tips

- Test a new workflow on one small layer first.
- For an *Any Processing tool* step, find the algorithm id in **Data Tools ★** or the Processing Toolbox. The tool must have an INPUT and an OUTPUT parameter, as most vector tools do.
