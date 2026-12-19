# Getting started

[← User guide](README.md)

## 1. Install the plugin

VectorForge works with **QGIS 3.22 or later** and **QGIS 4**.

**From a ZIP file**

1. In QGIS, open **Plugins → Manage and Install Plugins → Install from ZIP**.
2. Choose `vector_forge.zip` and press **Install Plugin**.

**From the source code**

```bash
git clone https://github.com/qamarbashir92/vector_forge_util.git
cd vector_forge_util
python scripts/install_plugin.py        # or: --qgis 4 for QGIS 4 only
```

Then restart QGIS.

**Enable it**

VectorForge is marked *experimental*. In **Plugins → Manage and Install Plugins → Settings**, tick **Show also experimental plugins**. Then go to **Installed** and tick **VectorForge**.

## 2. Open VectorForge

Click the VectorForge button on the toolbar, or choose **Vector → VectorForge → VectorForge**.

VectorForge works on the vector layers loaded in your QGIS project, so add your layers to QGIS first (drag files onto the map or use **Layer → Add Layer**).

## 3. The window

```
┌──────────────────────────────────────────────────────────────────────────┐
│ ☰  Refresh  5 vector layer(s)     🔍 Find tool...  ☑ Add result  ? Help │  ← top bar
├──────────────┬───────────────────────────────────────────────────────────┤
│ MERGE & QUERY│ ▼ How to use this tool                                    │
│  Mapping...  │   1. Pick a layer ...                                     │
│  SQL         │ ───────────────────────────────────────────────────────── │
│ QUALITY      │ Tool title                                                │
│  Health...   │ Input   ▸ Layer: [ roads      ▾]  ☐ Selected features only│
│  ...         │ Options ▸ ...                                             │
│              │ Result  ▸ ...                                             │
│ (sidebar)    │ Output: [ leave empty for a temporary layer ]   [ Run ]   │
├──────────────┴───────────────────────────────────────────────────────────┤
│ Ready.                                                    (status line) │
└──────────────────────────────────────────────────────────────────────────┘
```

### Top bar

| Control | What it does |
| ------- | ------------ |
| **☰** | Hides or shows the tool list. |
| **Refresh** | Reloads the layer list from the QGIS Layers panel. Usually you don't need it: VectorForge notices layers that are added or removed. |
| **🔍 Find tool...** | Filters the tool list as you type. Words such as `dissolve`, `csv` or `null` also find the right tool. Press `Enter` to open the first match. |
| **Add result to QGIS map** | When ticked, every file a tool writes is added to the map. |
| **? Help** | Opens the guide page for the current tool. The arrow next to it has more help links. |

### Tool list (sidebar)

The tools are shown as a tree, grouped into **Merge & Query**, **Quality**, **Edit**, **Export**, **Analyze** and **Automate**, with **History & Log** at the bottom. Click a group name (or its arrow) to collapse or expand it; VectorForge remembers which groups you closed. Click a tool to open it. VectorForge also remembers the last tool you used. While you type in **Find tool...**, only matching tools are shown and their groups open.

### A tool page

Most tools use the same layout, from top to bottom:

1. **How to use this tool**: the main steps, with a link to the full guide. It's collapsed by default: click the title to open or close it.
2. **Input**: the layer to work on. **Selected features only** limits the tool to the features you selected on the map. The grey line below shows the layer's CRS and feature count.
3. **Options**: the settings of the tool. Hover over an option to see a tooltip.
4. **Result**: a table or preview, where the tool has one.
5. **Footer**: the **Output** file and the **Run** button. Its label is the tool's action, such as *Join*, *Export* or *Fix all*.

## 4. Output: temporary or saved

- **Leave Output empty** to get a **temporary layer**. The box says *Leave empty for a temporary layer* when the tool allows it. A temporary layer is always added to the map and is deleted automatically after one day. This is handy for trying things out.
- **Choose a file** to keep the result. **Mapping & Merge** and **SQL → Run & Export** always need a file. The format comes from the file extension (`.gpkg`, `.shp`, `.geojson`...). VectorForge refuses to overwrite a file that's open in the project.

> **Tip:** to keep a temporary layer, right-click it in the Layers panel and choose **Export → Save Features As...**.

## 5. While a tool runs

A loader covers the window while a tool works, so you can't start the same job twice by accident. Long jobs show their progress. Press **Cancel** (or `Esc`) to stop.

Heavy work runs in the background, so QGIS stays responsive.

## 6. Your first run: check a layer's health

1. Load a polygon layer into QGIS.
2. Open VectorForge and click **Health Check** under *Quality*.
3. Pick your layer and press **Scan**.
4. Read the result table. For a problem row, press **Select problem features** to see the features on the map.
5. Press **Fix all** to write a fixed copy of the layer. Your original layer stays unchanged.

## 7. Next steps

- Browse the [list of tools](README.md#tools).
- Read the [FAQ](faq.md) if something doesn't work.
- Every run is recorded in [History & Log](tools/history-log.md).
