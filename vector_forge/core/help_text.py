"""Short in-plugin help for every tool page, and links to the online guide.

Pure Python (no QGIS imports) so it can be unit-tested. The keys match the
page keys in ``ui.main_dialog.SECTIONS``; each tool has a guide page in
``docs/tools/<slug>.md``.
"""

from html import escape

REPO_URL = "https://github.com/qamarbashir92/vector_forge_util"
DOCS_URL = REPO_URL + "/blob/main/docs/"
ISSUES_URL = REPO_URL + "/issues"

# page key -> guide file name in docs/tools/ (without .md)
TOOL_DOCS = {
    "mapping": "mapping-merge",
    "sql": "sql",
    "join": "table-join",
    "spatial_join": "spatial-join",
    "health": "health-check",
    "dupes": "duplicates",
    "topology": "topology",
    "compare": "compare-layers",
    "attrs": "attribute-editor",
    "simplify": "simplify",
    "coords": "coords-to-points",
    "export": "batch-export",
    "split": "split-by-attribute",
    "stats": "statistics",
    "workflows": "workflows",
    "tools": "data-tools",
    "history": "history-log",
}

# page key -> (steps, tip). Keep each to a few short lines: the full guide
# is one click away.
HELP = {
    "mapping": (
        ["Pick a <b>Primary Layer</b> and a <b>2nd Layer</b> with the same geometry type.",
         "Check the CRS line. If the CRSs differ, tick <b>Reproject 2nd layer</b>.",
         "Review the field mapping: matching columns are paired automatically. "
         "Choose <i>&lt;None&gt;</i> to leave a column empty, or untick <b>Include</b>.",
         "Choose an output file and press <b>Merge &amp; Export</b>."],
        "Validation runs before every merge and lists anything that must be fixed first."),
    "sql": (
        ["Tick the layers to query. Each one becomes a table (double-click to insert its name).",
         "Write one <code>SELECT</code> query. The geometry column is called "
         "<code>geometry</code>.",
         "Press <b>▶ Run</b> (Ctrl+Enter) to preview, then <b>Run &amp; Export</b> to save."],
        "Select part of the editor to run only that query."),
    "join": (
        ["Pick the layer and its key field.",
         "Pick the table (or <b>Add file...</b> for a CSV / Excel file) and its key field.",
         "Press <b>Check</b> to see how many keys match.",
         "Tick the table fields to add, then press <b>Join</b>."],
        "Keep <b>Normalize keys</b> on so that \"007\" matches 7 and \"ABC \" matches \"abc\"."),
    "spatial_join": (
        ["Pick the target layer (it receives the data) and the join layer.",
         "Choose a mode: attributes of matching features, a summary (count, sum, mean...), "
         "or the nearest features.",
         "Tick the join layer fields to bring across, choose an output and press <b>Join</b>."],
        "Different CRSs are fine: the join layer is reprojected on the fly."),
    "health": (
        ["Pick a layer and tick the checks you want.",
         "Press <b>Scan</b>.",
         "Select a row, then <b>Select problem features</b> or <b>Zoom to</b>.",
         "Press the row's fix button, or <b>Fix all</b>."],
        "Fixes always write a new layer. Your source layer is never changed."),
    "dupes": (
        ["Tick the fields to compare and/or choose a geometry comparison.",
         "Press <b>Find duplicates</b> and review the groups (double-click to zoom).",
         "Choose which copy to <b>Keep</b>.",
         "Select the extra copies, delete them, or export a layer without duplicates."],
        "<b>Delete extras from layer</b> edits the source layer, so it asks first."),
    "topology": (
        ["Pick a polygon or line layer.",
         "Polygons: tick <b>Overlaps</b> and/or <b>Gaps</b>. "
         "Lines: tick <b>Dangles / undershoots</b>.",
         "Press <b>Check topology</b>, then double-click an error to zoom to it."],
        "Use <b>Max gap area</b> so real holes, such as lakes, aren't reported as gaps."),
    "compare": (
        ["Pick the <b>Old layer</b>, the <b>New layer</b> and the shared <b>ID field</b>.",
         "Tick the attributes to compare and set the geometry tolerance.",
         "Press <b>Compare</b> and filter the result with <b>Show</b>."],
        "Tick <b>Add a diff layer</b> to see the changes on the map, coloured by "
        "<code>change_type</code>."),
    "attrs": (
        ["Pick a layer. Edit names, types and order in the fields grid, or tick <b>Delete</b>.",
         "Optionally add value operations (fill NULLs, replace, trim, area...) with "
         "<b>+ Queue operation</b>.",
         "Choose <b>Write a new layer</b> or <b>Edit layer in place</b>, then press <b>Apply</b>."],
        "Renaming, retyping, reordering and deleting fields always write a new layer."),
    "simplify": (
        ["Pick a line or polygon layer and a method.",
         "Move the tolerance slider and watch the vertex count and the area / length change.",
         "Press <b>Simplify</b> to write the result."],
        "A warning appears when features would collapse: lower the tolerance."),
    "coords": (
        ["Paste coordinates, one point per line, or <b>Load file...</b>.",
         "Leave <b>Format</b> on Auto, or choose it. Pick a CRS for projected X Y.",
         "Check the <b>Preview</b>: red lines can't be read and are skipped.",
         "Press <b>Create points</b>."],
        "Text after the coordinates becomes a label. A CSV header such as "
        "<code>name,lat,lon</code> is read by column name."),
    "export": (
        ["Tick the layers to export.",
         "Choose a format and <b>All layers into one file</b> or <b>One file per layer</b>.",
         "Optionally reproject or export only selected features.",
         "Choose the folder or file and press <b>Export</b>."],
        "The <code>{layer}</code> placeholder in the file name is replaced by each layer's name."),
    "split": (
        ["Pick a layer and the field to split by.",
         "Press <b>Load values</b> and untick the values you don't need.",
         "Choose a format, folder and file name pattern, then press <b>Split</b>."],
        "Placeholders: <code>{layer}</code>, <code>{field}</code>, <code>{value}</code>, "
        "<code>{n}</code>."),
    "stats": (
        ["Pick a layer and tick the fields.",
         "Optionally choose a <b>Group by</b> field and the group statistics.",
         "Press <b>Calculate</b>, then <b>Copy</b> the table or <b>Export CSV / Excel...</b>."],
        "Tick <b>Selected features only</b> to get statistics for your selection."),
    "workflows": (
        ["Press <b>+ Add step</b> to build the chain. Select a step to edit its settings.",
         "<b>Save</b> the workflow so you can use it again.",
         "Tick the layers to run on, choose format, folder and file name.",
         "Press <b>Run workflow</b>."],
        "Share workflows with colleagues using <b>Export...</b> and <b>Import...</b> (JSON)."),
    "tools": (
        ["Type in the <b>Tool</b> box to search every vector tool in the Processing "
         "Toolbox, or click a <b>★ Favourite</b>.",
         "Fill in the tool's own QGIS window and press <b>Run</b>."],
        "Press <b>☆</b> to add the open tool to your favourites."),
    "history": (
        ["Every run is listed with its parameters, status, time and output.",
         "Log lines are listed below the runs."],
        "<b>Clean temp files</b> deletes temporary results; they are also removed "
        "automatically after one day."),
}


def doc_url(key=None) -> str:
    """URL of the guide page for page ``key`` (the guide index if unknown)."""
    slug = TOOL_DOCS.get(key)
    return DOCS_URL + (f"tools/{slug}.md" if slug else "README.md")


def guide_url(page: str) -> str:
    """URL of a general guide page, e.g. ``guide_url("faq")``."""
    return DOCS_URL + page + ".md"


def help_html(key) -> str:
    """The "How to use" text for page ``key`` as simple Qt rich text."""
    entry = HELP.get(key)
    if entry is None:
        return ""
    steps, tip = entry
    items = "".join(f"<li>{s}</li>" for s in steps)
    html = f"<ol style='margin:0'>{items}</ol>"
    if tip:
        html += f"<p style='margin:4px 0 0 0'>💡 {tip}</p>"
    html += (f"<p style='margin:4px 0 0 0'><a href='{escape(doc_url(key), quote=True)}'>"
             "Read the full guide for this tool →</a></p>")
    return html
