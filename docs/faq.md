# FAQ and troubleshooting

[← User guide](README.md)

## Installing and opening

**I can't find VectorForge in the plugin list.**
VectorForge is marked experimental. In **Plugins → Manage and Install Plugins → Settings**, tick **Show also experimental plugins**.

**The layer dropdowns are empty.**
VectorForge only lists vector layers that are loaded in the current QGIS project. Add your layers to QGIS, then press **Refresh** in the top bar.

**I closed the welcome message. How do I see it again?**
Click the arrow next to **? Help** and choose **Show welcome tips**.

**Where is the "How to use" panel?**
It sits above each tool and is collapsed by default. Click **▸ How to use this tool** to open it, and click again to close it. VectorForge remembers your choice.

## Running tools

**"Layer ... has no selected features."**
**Selected features only** is ticked, but nothing is selected in that layer. Select some features on the map, or untick the option.

**"The output file is loaded in the project" / "locked".**
You can't write over a file that's open in QGIS. Choose another file name, or remove that layer from the project first.

**Where did my result go?**
- If **Output** was empty, the result is a temporary layer. It was added to the map and is deleted after one day.
- If you chose a file, the result is in that file. It's added to the map only when **Add result to QGIS map** is ticked.
- The [History & Log](tools/history-log.md) page lists the output path of every run.

**Nothing happens when I click a button.**
Another job may still be running. Wait for the loader to close, or press **Cancel**.

**A tool failed. How do I find out why?**
The error message has a **Show Details...** button with the full error. The same message is saved in [History & Log](tools/history-log.md). If you think it's a bug, [open an issue](https://github.com/qamarbashir92/vector_forge_util/issues) and include those details.

## Coordinate systems (CRS)

**Mapping & Merge says the CRSs differ.**
Tick **Reproject 2nd layer to primary CRS** to merge anyway. The second layer is then reprojected to match the first.

**"No valid CRS".**
The layer has no coordinate system set. In QGIS, open **Layer Properties → Source** and set the correct CRS.

**Distances and areas look wrong.**
Tolerances and distances are in the **layer's units**. In a geographic CRS such as EPSG:4326 that means degrees, not metres. Reproject the layer to a projected CRS (for example the right UTM zone) for work in metres. [Health Check](tools/health-check.md) warns about this in its *CRS sanity* check.

## Data

**Shapefile output fails with a field name error.**
Shapefile field names can have at most 10 characters. Rename the field in the tool (for example in the Mapping & Merge table or the [Attribute Editor](tools/attribute-editor.md)), or save to GeoPackage (`.gpkg`) instead.

**Table Join matches fewer rows than expected.**
Press **Check** and read the match report. Keep **Normalize keys** ticked so that `007`, `7` and `7.0` match. Also check that you chose the right key fields.

**Can I undo a change?**
Most tools write a **new** layer and never change your source. The exceptions ask you first:
- *Delete extras from layer* in [Duplicates](tools/duplicates.md)
- *Edit layer in place* in the [Attribute Editor](tools/attribute-editor.md)

Keep a backup before you use them.

## Plugin data

**Where does VectorForge keep its data?**
In a `data` folder inside the plugin folder: a small SQLite database (`vectorforge.db`) holds your settings and history, and `tmp/` holds temporary results. **Open data folder** on the History & Log page opens it.

**How do I free up disk space?**
On the History & Log page, press **Clean temp files**. Old temporary files are also deleted automatically when QGIS starts.
