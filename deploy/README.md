# Installing the Oblikovati SolidWorks exporter

This is an **external Python script** that drives SolidWorks over its COM API. There is no
compiled, registered, or code-signed add-in — you run a script while SolidWorks is open.

## What's in the zip

```
<unzipped>/
  oblikovati_export.py         the script you run
  oblikovati_exporter_sw/      the exporter package (imported by the script)
```

## Requirements

- Windows with **SolidWorks** installed.
- **Python 3.8+** with **`pywin32`** installed (`pip install pywin32`). Any standard Python
  works — the exporter package itself has no other dependencies.

## Use

1. Open your part or assembly in SolidWorks.
2. From a command prompt in the unzipped folder, run:

   ```
   python oblikovati_export.py
   ```

The script attaches to the running SolidWorks, reads the active document through the
SolidWorks API, and writes an `.opd` (part) / `.oad` (assembly) next to the source file —
or to the temp folder if the document is unsaved — keeping the parametric history. A
summary of what was exported, and anything that needs attention, is shown in a SolidWorks
message box and printed to the console. Reading is non-destructive: the script only
queries feature definitions, it never edits or rebuilds the model.

> SolidWorks does not ship an embedded Python interpreter and does not officially support
> Python, but its COM API is fully drivable from Python via `pywin32` — the approach used
> here. See `docs/solidworks-python-scripting.md` for details and the alternative of a
> native VBA macro.
