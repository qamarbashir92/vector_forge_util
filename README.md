# Link into QGIS 4 (the version you have installed)

# from root fodler op4n cmd and paste

python scripts/install_plugin.py --qgis 4

# VectorForge (QGIS plugin)

VectorForge is a QGIS plugin that puts everyday vector tasks in one window. The tools are listed in a sidebar, grouped by task:

| Group | Tools |
| ----- | ----- |
| Merge & Query | **Mapping & Merge**, **SQL**, **Table Join**, **Spatial Join** |
| Quality | **Health Check**, **Duplicates**, **Topology**, **Compare Layers** |
| Edit | **Attribute Editor**, **Simplify**, **Coords → Points** |
| Export | **Batch Export**, **Split by Attribute** |
| Analyze | **Statistics** |
| Automate | **Workflows**, **Data Tools ★** (Processing Toolbox with favourites) |

It works with **QGIS 3.22+ (Qt5)** and **QGIS 4.x (Qt6)**. The plugin uses `qgis.PyQt` with fully scoped enums so the same code runs on both.

## Repository layout

```
vector_forge_util/
├── vector_forge/              # the QGIS plugin package (this folder goes into python/plugins)
│   ├── __init__.py            # classFactory
│   ├── metadata.txt
│   ├── plugin.py              # toolbar button + Vector menu entry
│   ├── icon.svg
│   ├── core/                  # logic, no widgets
│   │   ├── mapper.py          # field auto-matching, mapping validation, refactorfields mapping (pure Python)
│   │   ├── sql_helpers.py     # SQL quoting, comment stripping, validation, snippets (pure Python)
│   │   ├── transforms.py      # Processing Toolbox search ranking + quick tools (pure Python)
│   │   ├── paths.py           # output path / driver / lock checks (pure Python)
│   │   ├── logdb.py           # SQLite log/settings/temp-file store (pure Python)
│   │   ├── health.py, attrs.py, exporter.py, joins.py, dupes.py, diff.py,
│   │   │   stats.py, coords.py, workflows.py   # tool logic (pure Python)
│   │   ├── jobs.py            # background read jobs (scan, compare, topology, values)
│   │   ├── steps.py           # Processing step builders for the tools
│   │   ├── processor.py       # MergeJob, virtual-layer SQL
│   │   ├── worker.py          # background pipeline (QgsProcessingAlgRunnerTask / QgsTask)
│   │   └── qgis_utils.py      # Qt5/Qt6 and QGIS 3/4 compatibility helpers
│   └── ui/
│       ├── main_dialog.py     # single window: top bar, sidebar of tools, busy and loader
│       ├── page_base.py       # shared page template (input, options, output, Run)
│       ├── loader.py          # animated loader overlay (blocks repeated clicks)
│       ├── mapping_tab.py, sql_tab.py, transform_tab.py, history_tab.py
│       ├── health_page.py, attr_page.py, export_page.py, split_page.py, join_page.py,
│       │   spatial_join_page.py, dupes_page.py, topology_page.py, compare_page.py,
│       │   stats_page.py, coords_page.py, simplify_page.py, workflow_page.py
│       └── widgets.py         # project-synced layer combo and checklist, output path picker
├── scripts/install_plugin.py  # symlink or copy the plugin into a QGIS profile
└── tests/                     # unit tests (pure Python) + QGIS integration tests
```

## Install for development

```bash
git clone https://github.com/qamarbashir92/vector_forge_util.git
cd vector_forge_util

# Symlink vector_forge/ into every QGIS 3/4 "default" profile that exists
python scripts/install_plugin.py

# Other options
python scripts/install_plugin.py --qgis 4 --profile default   # a single QGIS version or profile
python scripts/install_plugin.py --mode copy                   # copy instead of linking
python scripts/install_plugin.py --dest "/path/to/python/plugins"
python scripts/install_plugin.py --uninstall
```

The script looks for profiles in these folders:

| OS      | Profile folder                                                |
| ------- | ------------------------------------------------------------- |
| Windows | `%APPDATA%\QGIS\QGIS3\profiles\<profile>` (and `QGIS4`)       |
| macOS   | `~/Library/Application Support/QGIS/QGIS3/profiles/<profile>` |
| Linux   | `~/.local/share/QGIS/QGIS3/profiles/<profile>`                |

On Windows, a real symlink needs Developer Mode or an admin shell. Without either, the script creates a **directory junction**, which needs no special rights. In link mode, edits you make in the repo are live in QGIS.

After installing:

1. Restart QGIS.
2. Open **Plugins → Manage and Install Plugins → Installed** and enable **VectorForge**. Experimental plugins must be allowed in _Settings_.
3. Open the plugin from the toolbar icon or from **Vector → VectorForge**.

### Reloading code with Plugin Reloader

1. Install **Plugin Reloader** from the plugin manager.
2. Open its configuration, choose `vector_forge`, and optionally tick _Run the plugin after reloading_.
3. After editing code, press the Plugin Reloader button (or `F5` when configured). This unloads VectorForge, re-imports the modules and loads it again. You don't need to restart QGIS.

## Using the plugin

### Window layout

- The **sidebar** on the left lists the tools by group. Click a tool to open it; the plugin remembers the last tool you used. **☰** hides or shows the sidebar, and **🔍 Find tool...** filters it (press `Enter` to open the first match).
- Every new tool page has the same layout: a title and short description, an **Input** group (layer and *Selected features only*), the tool options, a result area, and a footer with the **Output** path and the Run button.
- **Output**: leave it empty to get a **temporary layer** (a file in the plugin's `data/tmp` folder that is deleted after one day, always added to the map), or choose a file to keep the result.

### Top bar

- **Refresh** reloads vector layers from the Layers panel. The plugin also syncs automatically on `layersAdded`, `layersRemoved` and project clear. Current selections are kept when those layers still exist.
- **Add result to QGIS map** (checked by default) loads each output into the project.

### Loader and busy protection

Every action (Refresh, Merge & Export, Preview, Run & Export, opening and running a transformation tool, Clean temp files) shows an animated **loader overlay**. The overlay covers the window and swallows clicks, and the busy guard ignores repeated triggers, so an action can't start twice. Long operations show step and percent progress, and you can stop them with **Cancel** (or `Esc`).

### Mapping & Merge

1. Pick a **Primary Layer** and a **2nd Layer**. A second, distinct layer is picked automatically. Under each dropdown, a light grey line shows the layer's **CRS** and **feature count** (for example `CRS: EPSG:4326 - WGS 84 · 1,234 features`). The labels update live if you change a layer's CRS.
2. **CRS check.** A status line compares the two CRSs:
   - ✔ **Same CRS**: the layers are merged directly.
   - ⚠ **CRSs differ**: tick **Reproject 2nd layer to primary CRS (EPSG:xxxx)** to merge. If you press Merge without ticking it, VectorForge shows both CRSs and asks whether to reproject. **Yes** ticks the option and continues. **No** cancels the merge. Layers in different CRSs are never merged without your OK.
   - ✖ **No valid CRS** on either layer: the merge is blocked until you set the CRS in *Layer Properties*.
3. The table lists every primary column next to a dropdown of 2nd-layer columns. Columns are auto-matched in this order: exact name, then case-insensitive, then a normalized match that ignores `_`, spaces and case. Matching runs again when either layer or its columns change.
4. Edit **Output Field Name** and untick **Include** for columns you don't want. Choose `<None>` to fill a column with NULL for 2nd-layer features.
5. Choose an output file (`.gpkg`, `.shp` or `.geojson`) and press **Merge & Export**.

The merge pipeline runs in a background thread:
`native:refactorfields` (primary) → `native:refactorfields` (2nd, `NULL` for `<None>`) → `native:reprojectlayer` (only if the CRSs differ **and** you allowed it) → `native:mergevectorlayers` → `native:deletecolumn` (removes the `layer`/`path` tracking fields unless you choose to keep them).

**Validation always runs before a merge.** Pressing Merge runs the CRS check first, then a full validation. The pipeline builder (`MergeJob.steps()`) validates again and refuses to build an invalid merge, so a merge can't start with bad inputs even when called from scripts. Validation checks for:

- empty, invalid or identical layers
- different geometry types
- a missing or invalid CRS, or different CRSs without reprojection allowed
- duplicate or empty output names
- Shapefile's 10-character field name limit
- reserved names
- output paths that are missing, unwritable, locked, or currently loaded in the project

### SQL

- Tick layers in the list. Each layer appears as a SQL table under a safe alias such as `roads_2024`. Double-click a layer to insert its alias.
- Quick-insert buttons add templates for `ST_Intersects`, `ST_Within`, `ST_Buffer`, `ST_Distance`, `ST_Area` and `GROUP BY`. The geometry column of a layer is named `geometry`.
- **Query editor:** line numbers, current-line highlight and SQL colours (keywords, functions, strings, comments). The toolbar above the editor has:
  - **▶ Run** (`Ctrl+Enter` or `F5`): runs the query and previews the result.
  - **↶ / ↷**: undo and redo.
  - **--**: comments or uncomments the current or selected lines (`Ctrl+/`).
  - **Copy**: copies the whole query to the clipboard.
  - **Clear**: empties the editor. `Ctrl+Z` brings the text back.
  - **A− / A+**: font size (also `Ctrl+-`, `Ctrl++` or `Ctrl`+mouse wheel). The size is remembered.
  - `Tab` inserts 4 spaces and `Enter` keeps the indent of the line. The cursor line and column show under the editor.
- **Run the whole query or a selection:** with nothing selected, Run and Run & Export run the whole editor. If you select text (for example one of several queries), only the selection runs. A label under the editor shows which one will run.
- **Run (preview)** counts the rows and shows a sample in a background task.
- **Run & Export** writes the result to disk and can load it into the map.
- Each run must be a single `SELECT`/`WITH` statement. `--` and `/* */` comments are ignored. If the editor holds several statements, select the one you want to run.

### Data Tools ★

This tab is a gateway to the **vector tools** of the **QGIS Processing Toolbox**. It includes QGIS native, GDAL and GRASS tools, plus tools from any providers that plugins add. Only tools that read or write vector layers are listed. Tools that use raster, mesh or point cloud data (for example Rasterize, Polygonize, Zonal statistics) and tools without any layer input or output are hidden.

1. **Find a tool.** Type in the **Tool** search box. Matches come from every vector tool by name, id, group, provider or tag. Exact and prefix name matches are listed first. All the words you type must match, so `ring buffer` finds *Multi-ring buffer*. You can also open the dropdown to browse the full list, or use a **★ Favourites** button. Press **☆** next to the search box to add the open tool to your favourites; right-click a favourite to remove it or move it left/right. The default favourites are Reproject Layer, Buffer, Dissolve, Fix Geometries and Clip.
2. **Use the tool.** When you choose a tool, its own QGIS window opens **inside the plugin**. It's the same window as the Processing Toolbox, with Parameters, Log, Help, *Run as Batch Process* and the "Open output file after running" options. Fill in the inputs there and press **Run**.
3. **Loader while it runs.** The VectorForge loader covers the window and shows the tool's progress. **Cancel** stops the tool if the tool supports cancelling. The run is recorded in History. If QGIS rejects the parameters, its warning appears and the loader clears.
4. **Close.** QGIS's **Close** button removes the tool and shows the placeholder again. Picking another tool replaces the current one.

The tool list refreshes by itself when Processing providers are added or removed, for example when a plugin is enabled.

### Table Join

Join the columns of a table (CSV, Excel or any layer; **Add file...** loads a table file into the project) to a layer by a key field.

- **Check** compares the keys first and shows a **match report**: matched features, layer features without a match, unused table keys, duplicate table keys (only the first row is joined), empty keys and different key types. **Show unmatched keys** lists them.
- **Normalize keys** (on by default) trims spaces, ignores case and leading zeros, and treats `12.0` as `12`, so `"007"` matches `7`.
- Choose the table fields to add, an optional prefix, and whether to drop layer features without a match. **Join** runs the check first if you haven't.

### Spatial Join

For each feature of the target layer, take data from the join layer:

- **Attributes of matching features** (intersect, contain, equal, touch, overlap, are within, cross): one feature per match, first match only, or largest overlap only.
- **Summary**: count, unique, min, max, range, sum, mean, median, std dev and more for the chosen join fields.
- **Nearest**: the *k* nearest features with their distance, optionally within a maximum distance.

The join layer is reprojected on the fly when its CRS differs.

### Health Check

Press **Scan** to check a layer for invalid geometries (with the reason, such as *Self-intersection*), null/empty geometries, duplicate geometries, single/multi-part mix (and Z/M), CRS problems (no CRS, degrees in a projected CRS or the other way round), fields that are always NULL and, optionally, duplicate values in a key field.

- Select a row and press **Select problem features** or **Zoom to** (double-click works too).
- Each fixable row has its own button (**Fix**, **Remove**, **Make multi**, **Drop**); **Fix all** applies every fix in a safe order: fix geometries → remove empty → remove duplicates → promote to multi → drop empty fields. Fixes always write a new layer.
- **Export report...** saves the result as CSV.

### Duplicates

Tick the fields to compare and/or compare geometry (identical, or the same within a tolerance). **Find duplicates** lists the groups; double-click to zoom. Choose which feature to keep (first, last, largest, or most filled-in), then **Select extra copies**, **Delete extras from layer** (in place, after a confirmation), or **Export unique** to write a copy without duplicates. Your selection is restored afterwards.

### Topology

- Polygons: **overlaps** (the overlapping area) and **gaps** (holes between polygons; *Max gap area* ignores real holes larger than a size).
- Lines: **dangles** (free line ends) and **undershoots** (ends closer than the search distance to another line).

Errors are listed (double-click zooms and flashes the error) and added to the map as an error layer.

### Compare Layers

Compare an old and a new version of a layer by a shared ID field. The result lists **added**, **deleted** and **changed** features (attribute changes as `field: old → new`, geometry changes with the shift and area/length difference above a tolerance). Duplicate IDs are reported. A **diff layer** with a `change_type` field can be added to the map.

### Attribute Editor

- **Fields grid**: rename, change type, length or precision, tick **Delete**, and reorder with **↑ ↓**. These changes always write a new layer (`native:refactorfields`).
- **Value operations** are queued and run top to bottom: Fill NULL values (optionally blanks too), Find & replace (plain text or regex, match case), Trim spaces, Change case, Auto ID / numbering, Add area / length / perimeter (ellipsoidal or planar, in m², ha, km², acres, m, km, ft, mi...), Add X / Y of the centroid (layer CRS or WGS 84). New target fields are created automatically.
- **Mode**: *Edit layer in place* writes to the source (after a confirmation; the layer must not be in edit mode) or *Write a new layer*.

### Simplify

Choose Douglas-Peucker, snap to grid or Visvalingam and move the slider. The preview shows the vertex count before → after and how much the total area/length changes, and warns when geometries would collapse. **Simplify** writes the result.

### Coords → Points

Paste coordinates or **Load file...**. Each line is read automatically: decimal degrees (`33.6844, 73.0479`), DMS (`31°32'59"N 74°20'37"E`, `N33 41 12.5 E73 2 45`), UTM with zone and MGRS band (`43S 312345 3723456`), or projected X Y in a CRS you choose. Text after the coordinates becomes a label. A table with a header (`name,lat,lon`) is read by column name and the other columns become attributes. Lat/lon given the wrong way round is swapped automatically. Lines that can't be read are shown in red and skipped.

### Batch Export

Tick layers, choose a format (GeoPackage, Shapefile, GeoJSON, FlatGeobuf, KML, CSV with or without WKT geometry, GML, Excel) and either **All layers into one file** (GeoPackage) or **One file per layer** with a file name pattern (`{layer}`). Optionally reproject and export only selected features. Existing files are overwritten after a confirmation.

### Split by Attribute

Pick a field and press **Load values** to see each unique value with its count. Untick values you don't need, choose a format, folder and file name pattern (`{layer}`, `{field}`, `{value}`, `{n}`), and press **Split**.

### Statistics

Per-field summary (count, filled, NULL, unique, min, max, mean, sum, std dev, median, most common text) or, with **Group by**, one row per group with the statistics you tick (`<field>_sum`, `<field>_mean`...). **Copy** puts the table on the clipboard; **Export** writes CSV or Excel.

### Workflows

Build a chain of steps with **+ Add step**: fix geometries, reproject, clip, filter by expression, buffer, dissolve, simplify, multipart ↔ single part, delete duplicate geometries, drop Z/M, delete or keep fields, field calculator, or **any Processing tool** (algorithm id + JSON parameters; INPUT and OUTPUT are filled in). Select a step to edit its settings. **Save** / **Save as...** stores the workflow; **Import... / Export...** share workflows as JSON. Tick the layers to run on, choose a format, folder and file name pattern (`{layer}_{workflow}`) and press **Run workflow**.

### History & Log

This tab shows the run history and log lines from the plugin database. Buttons:

- **Clean temp files**: deletes intermediate files.
- **Clear history**: removes the run history and log lines.
- **Open data folder**: opens the folder that holds the database.

## Plugin data (SQLite)

Runtime data lives in `vector_forge/data/`, which git ignores:

- `vectorforge.db` has four tables:
  - `logs`: log lines
  - `runs`: one row per operation, with parameters, status, duration and output path
  - `settings`: last used paths and SQL
  - `temp_files`: intermediate files waiting to be cleaned up
- `tmp/` holds intermediate files from the merge pipeline. Files older than one day are purged when the plugin loads. **Clean temp files** purges them immediately.

## Tests

The pure logic in `mapper`, `sql_helpers`, `paths`, `transforms` (tool search), `logdb` and the tool modules (`health`, `attrs`, `exporter`, `joins`, `dupes`, `diff`, `stats`, `coords`, `workflows`) has no QGIS imports. It runs with any Python 3.8+ interpreter:

```bash
python -m unittest discover -s tests -t . -v
# or, if pytest is installed:
python -m pytest tests -v
```

`tests/test_qgis_integration.py` and `tests/test_tools_qgis.py` run the real Processing pipelines (sync and background), every tool's jobs, and drive the dialog headlessly. It needs **QGIS's Python**; with any other interpreter it is skipped automatically.

```bat
:: Windows (OSGeo4W / standalone installer). Adjust the version folder.
"C:\Program Files\QGIS 4.0.1\bin\python-qgis.bat" -m unittest discover -s tests -t . -v
```

```bash
# Linux
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -t . -v
# macOS (QGIS.app bundle)
/Applications/QGIS.app/Contents/MacOS/bin/python3 -m unittest discover -s tests -t . -v
```

## Packaging

To build a zip for _Install from ZIP_, run this from the repo root:

```bash
python scripts/install_plugin.py --mode copy --dest build && (cd build && zip -r ../vector_forge.zip vector_forge)
```
