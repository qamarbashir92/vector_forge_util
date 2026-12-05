# Link into QGIS 4 (the version you have installed)

# from root fodler op4n cmd and paste

python scripts/install_plugin.py --qgis 4

# VectorForge (QGIS plugin)

VectorForge is a QGIS plugin that puts three vector workflows in one window:

1. **Data Mapping & Merge**: map the fields of a 2nd layer onto a primary layer side by side, align both schemas, reproject the 2nd layer if needed, and merge them into one output file.
2. **SQL**: write SpatiaLite SQL against project layers through QGIS Virtual Layers, preview the result, and export it.
3. **Data Tools**: search the vector tools of the QGIS Processing Toolbox and use the chosen tool's own QGIS window, embedded in the plugin.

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
│   │   ├── processor.py       # MergeJob, virtual-layer SQL
│   │   ├── worker.py          # background pipeline (QgsProcessingAlgRunnerTask / QgsTask)
│   │   └── qgis_utils.py      # Qt5/Qt6 and QGIS 3/4 compatibility helpers
│   └── ui/
│       ├── main_dialog.py     # single window: top bar, tabs, busy and loader handling
│       ├── loader.py          # animated loader overlay (blocks repeated clicks)
│       ├── mapping_tab.py, sql_tab.py, transform_tab.py, history_tab.py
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

### Top bar (all tabs)

- **Refresh** reloads vector layers from the Layers panel. The plugin also syncs automatically on `layersAdded`, `layersRemoved` and project clear. Current selections are kept when those layers still exist.
- **Add result to QGIS map** (checked by default) loads each output into the project.

### Loader and busy protection

Every action (Refresh, Merge & Export, Preview, Run & Export, opening and running a transformation tool, Clean temp files) shows an animated **loader overlay**. The overlay covers the window and swallows clicks, and the busy guard ignores repeated triggers, so an action can't start twice. Long operations show step and percent progress, and you can stop them with **Cancel** (or `Esc`).

### Tab 1: Data Mapping & Merge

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

### Tab 2: SQL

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

### Tab 3: Data Tools

This tab is a gateway to the **vector tools** of the **QGIS Processing Toolbox**. It includes QGIS native, GDAL and GRASS tools, plus tools from any providers that plugins add. Only tools that read or write vector layers are listed. Tools that use raster, mesh or point cloud data (for example Rasterize, Polygonize, Zonal statistics) and tools without any layer input or output are hidden.

1. **Find a tool.** Type in the **Tool** search box. Matches come from every vector tool by name, id, group, provider or tag. Exact and prefix name matches are listed first. All the words you type must match, so `ring buffer` finds *Multi-ring buffer*. You can also open the dropdown to browse the full list, or use a **Quick tools** button (Reproject Layer, Buffer, Dissolve, Fix Geometries, Clip).
2. **Use the tool.** When you choose a tool, its own QGIS window opens **inside the plugin**. It's the same window as the Processing Toolbox, with Parameters, Log, Help, *Run as Batch Process* and the "Open output file after running" options. Fill in the inputs there and press **Run**.
3. **Loader while it runs.** The VectorForge loader covers the window and shows the tool's progress. **Cancel** stops the tool if the tool supports cancelling. The run is recorded in History. If QGIS rejects the parameters, its warning appears and the loader clears.
4. **Close.** QGIS's **Close** button removes the tool and shows the placeholder again. Picking another tool replaces the current one.

The tool list refreshes by itself when Processing providers are added or removed, for example when a plugin is enabled.

### Tab 4: History & Log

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

The pure logic in `mapper`, `sql_helpers`, `paths`, `transforms` (tool search) and `logdb` has no QGIS imports. It runs with any Python 3.8+ interpreter:

```bash
python -m unittest discover -s tests -t . -v
# or, if pytest is installed:
python -m pytest tests -v
```

`tests/test_qgis_integration.py` runs the real Processing pipeline (sync and background) and drives the dialog headlessly. It needs **QGIS's Python**; with any other interpreter it is skipped automatically.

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
