# Oblikovati.Exporter.SolidWorks

A SolidWorks → **Oblikovati** exporter, written as an **external Python script** that drives
SolidWorks over its COM API (via `pywin32`). It reads the open part/assembly through the
SolidWorks API and writes a native, fully-parametric Oblikovati document (`.opd` part /
`.oad` assembly). It transcribes SolidWorks' feature history — parameters with formulas,
sketches with relations and dimensions, sketch-based features, datums, patterns, and the
assembly tree — so the result stays parametric and recomputes in Oblikovati. It does
**not** dump B-rep/STEP geometry.

You run it while SolidWorks is open — there is **no compiled, registered, code-signed
add-in** to install.

## What it exports

- **Parameters / equations** → `parameters` (units inline, formulas referencing other
  parameters by name).
- **Sketches**: the full curve set (line, circle, arc, ellipse, elliptical-arc, spline),
  real **geometric relations** (coincident, horizontal/vertical, parallel, perpendicular,
  collinear, equal-length, concentric, equal-radius, tangent, midpoint, fix, symmetry) and
  **dimensions** linked to parameter expressions.
- **Datum planes** → fixed-frame work features.
- **Sketch-based solids**: extrude, revolve, **sweep**, **loft**.
- **Patterns / mirror**: linear, circular, mirror.
- **Dress-ups**: fillet, chamfer, shell, draft, and holes (with their explicit drill
  centres). Edge/face selections are carried as geometric descriptors (ADR-0040), so they
  rebind on recompute without Oblikovati lineage keys.

Anything the exporter cannot translate is listed in an export report shown to the user —
never silently dropped, never STEP-substituted.

## Architecture

The code lives under `python/`. Dependencies flow downward; only the `sw` layer imports
`win32com`, and it is imported lazily, so the rest of the package imports anywhere.

```
SolidWorks live session (COM)
   │   oblikovati_exporter_sw/sw        COM adapter      (imports win32com; runs only vs SW)
   ▼
oblikovati_exporter_sw/model            host-neutral IR  (plain dataclasses, no COM)
   │   oblikovati_exporter_sw/translate translation core (IR → recipe — pure)
   ▼
oblikovati_exporter_sw/recipe           Oblikovati recipe dataclasses + a YAML emitter
   ▼
.opd / .oad
```

The pivot is the **host-neutral IR**: the adapter's only job is `SolidWorks → IR`, and the
translator (`IR → recipe`) has no COM dependency, so it runs and is unit-tested on any
runner. This layering (and the recipe/translate core) is shared with the NX exporter.

## Install & use

The release ships a zip (see `deploy/README.md`):

```
<unzipped>/
  oblikovati_export.py         the script you run
  oblikovati_exporter_sw/      the exporter package (imported by the script)
```

Requirements: Windows with SolidWorks, and Python 3.8+ with `pywin32`
(`pip install pywin32`). Then open a part/assembly and run:

```
python oblikovati_export.py
```

It attaches to the running SolidWorks, writes the `.opd` (or `.oad` + component files) next
to the source file, and shows a summary. Reading is non-destructive. See
`docs/solidworks-python-scripting.md` for the scripting approach and constraints (and the
native-VBA alternative).

## Develop & test (no SolidWorks required)

The host-neutral core (recipe / model / translate / entry) is COM-free and fully
unit-tested.

```
cd python
python -m pip install -r requirements-dev.txt
python -m pytest --cov=oblikovati_exporter_sw --cov-report=term-missing
```

The `sw/` adapter is excluded from coverage — it imports `win32com` and only runs against a
live SolidWorks session, so its COM member shapes are confirmed there, not in CI.

## Round-trip validation

`scripts/roundtrip_python.sh <oblikovati-cli>` emits golden documents with the exporter and
opens each with the real Oblikovati reader, asserting they load and (for fully-constrained
parts) recompute to DOF 0 with closed profiles. The emitter is also snapshot-tested against
the committed goldens under `python/tests/goldens/`.

## CI & distribution

`.github/workflows/build.yml` runs on every push/PR: **python-core** (`pytest` + the >80%
coverage gate) and **python-roundtrip** (opens every generated golden with the real Go
reader). `.github/workflows/release.yml` runs on every merge to `main`, packaging the zip
(`scripts/package_python.sh`) and attaching `Oblikovati.Exporter.SolidWorks-<ver>.zip` to a
GitHub **prerelease** (`v0.1.<run>`). These are alpha builds — validate on your SolidWorks
version before production use.

## License

GPL-2.0-only.
