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

## Using VectorForge

📖 **[Read the user guide](docs/README.md)**: [getting started](docs/getting-started.md), a page for every tool, and an [FAQ](docs/faq.md).

**Quick start**

1. Install the plugin (from a ZIP, or see [Development](#development)) and enable **VectorForge** in **Plugins → Manage and Install Plugins**. Tick *Show also experimental plugins* in *Settings* first.
2. Load your vector layers into QGIS.
3. Open VectorForge from the toolbar or **Vector → VectorForge**.
4. Pick a tool in the sidebar, choose a layer, set the options and press the Run button at the bottom of the page.

**Help inside the plugin**

- Each tool shows a collapsible **How to use this tool** panel with the main steps.
- Options have tooltips: hover the mouse over them.
- **? Help** (top right) opens the guide page for the current tool. Its menu links to *Getting started*, the FAQ and the issue tracker.
- **Vector → VectorForge → User guide** opens the guide from the QGIS menu.

### Tool guides

| Merge & Query | Quality | Edit | Export & Analyze | Automate |
| ------------- | ------- | ---- | ---------------- | -------- |
| [Mapping & Merge](docs/tools/mapping-merge.md) | [Health Check](docs/tools/health-check.md) | [Attribute Editor](docs/tools/attribute-editor.md) | [Batch Export](docs/tools/batch-export.md) | [Workflows](docs/tools/workflows.md) |
| [SQL](docs/tools/sql.md) | [Duplicates](docs/tools/duplicates.md) | [Simplify](docs/tools/simplify.md) | [Split by Attribute](docs/tools/split-by-attribute.md) | [Data Tools ★](docs/tools/data-tools.md) |
| [Table Join](docs/tools/table-join.md) | [Topology](docs/tools/topology.md) | [Coords → Points](docs/tools/coords-to-points.md) | [Statistics](docs/tools/statistics.md) | [History & Log](docs/tools/history-log.md) |
| [Spatial Join](docs/tools/spatial-join.md) | [Compare Layers](docs/tools/compare-layers.md) | | | |

Found a bug or have an idea? [Open an issue](https://github.com/qamarbashir92/vector_forge_util/issues).

## Development

### Install for development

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

### Repository layout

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
│   │   ├── help_text.py       # in-plugin "How to use" text + user-guide links (pure Python)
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
├── docs/                      # user guide (Markdown): getting started, FAQ, one page per tool
├── scripts/install_plugin.py  # symlink or copy the plugin into a QGIS profile
└── tests/                     # unit tests (pure Python) + QGIS integration tests
```

### Writing the user guide

- The guide lives in `docs/` as Markdown: `README.md` (index), `getting-started.md`, `faq.md` and `tools/<tool>.md`. Each tool page follows the same outline: purpose → steps → options → result → tips.
- The **How to use** panel text for each tool is in `vector_forge/core/help_text.py` (`HELP`), and `TOOL_DOCS` maps each sidebar key to its guide page.
- When you add a tool to `SECTIONS` in `ui/main_dialog.py`, also add its `HELP` entry, its `TOOL_DOCS` entry and a `docs/tools/` page. `tests/test_help.py` fails until all three exist, and it also checks that every relative link in `docs/` resolves.

### Plugin data (SQLite)

Runtime data lives in `vector_forge/data/`, which git ignores:

- `vectorforge.db` has four tables:
  - `logs`: log lines
  - `runs`: one row per operation, with parameters, status, duration and output path
  - `settings`: last used paths and SQL
  - `temp_files`: intermediate files waiting to be cleaned up
- `tmp/` holds intermediate files from the merge pipeline. Files older than one day are purged when the plugin loads. **Clean temp files** purges them immediately.

### Tests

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

### Packaging

To build a zip for _Install from ZIP_, run this from the repo root:

```bash
python scripts/install_plugin.py --mode copy --dest build && (cd build && zip -r ../vector_forge.zip vector_forge)
```
