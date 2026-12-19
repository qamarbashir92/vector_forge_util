# Data Tools ★

[← User guide](../README.md) · Group: **Automate**

A quick way into the **vector tools of the QGIS Processing Toolbox**, including QGIS, GDAL and GRASS tools and tools from other plugins, with search and favourites.

**Use it when** you need a QGIS tool that VectorForge doesn't have its own page for, such as Buffer, Clip, Dissolve or Centroids.

## Steps

1. **Find a tool.** Type in the **Tool** box. Every word must match the tool's name, id, group, provider or tags, so `ring buffer` finds *Multi-ring buffer*. You can also open the dropdown and browse, or click a button under **★ Favourites**.
2. **Use it.** The tool's own QGIS window opens inside VectorForge. It's the same window as in the Processing Toolbox, with *Parameters*, *Log*, *Help* and *Run as Batch Process*. Fill it in and press **Run**.
3. While it runs, the loader shows its progress. **Cancel** stops it if the tool supports that.
4. Press the tool's **Close** button when you're done, or pick another tool.

## Favourites

- Press **☆** next to the search box to add the open tool to your favourites.
- Right-click a favourite to remove it or move it left or right.
- The default favourites are Reproject Layer, Buffer, Dissolve, Fix Geometries and Clip.

## Tips

- Only tools that read or write **vector** layers are listed. Raster, mesh and point-cloud tools are hidden.
- The list updates by itself when you enable a plugin that adds Processing tools.
- Runs are recorded in [History & Log](history-log.md).
