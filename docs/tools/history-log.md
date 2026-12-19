# History & Log

[← User guide](../README.md)

See every operation VectorForge has run and its log messages, and manage the plugin's temporary files.

## What you see

- **Runs** (top table): one row per operation, with its parameters, status (success, failed, cancelled), duration and output path. Use it to find where a result was saved, or why it failed.
- **Logs** (bottom table): messages such as files written, warnings and errors.

The path of the plugin's database is shown at the top right.

## Buttons

| Button | What it does |
| ------ | ------------ |
| **Reload** | Refreshes both tables. |
| **Clean temp files** | Deletes temporary results now. They're also deleted automatically after one day. |
| **Clear history** | Removes all runs and log lines. Your settings and saved workflows are kept. |
| **Open data folder** | Opens the folder that holds the database and temporary files. |

## Tips

- Before you report a problem, copy the failed run and its log lines from here into the issue.
- If you want to keep a temporary layer, save it with **Export → Save Features As...** in QGIS **before** cleaning temp files.
