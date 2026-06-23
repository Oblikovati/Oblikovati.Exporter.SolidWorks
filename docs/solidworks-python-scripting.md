# SolidWorks scripting — approach and constraints

This records how the exporter drives SolidWorks and the constraints it is built around,
with the sources consulted.

## Why an external Python script (over COM)

- SolidWorks officially supports **C++, C#, and VB** for its API, plus **VBA macros**
  in-process. It does **not** officially support Python and ships no embedded Python
  interpreter.
- However, the SolidWorks API is a **COM** automation interface, and COM is fully drivable
  from Python via **`pywin32`** (`win32com.client.Dispatch("SldWorks.Application")` /
  `GetActiveObject`). This is a well-established community approach.
- Running an external Python script needs **no compiled, registered, or code-signed
  add-in** — you attach to a running SolidWorks and read the active document. (A native
  **VBA macro** would be the zero-install in-process alternative; it shares the same COM
  object model, so the mapping here ports to VBA directly if ever needed.)

## Constraints the code honours

1. **The adapter is the only COM-aware layer.** Only `oblikovati_exporter_sw/sw` imports
   `win32com`; everything below (`model` / `translate` / `recipe` / `entry`) is host-neutral
   and unit-tested + round-tripped on a stock runner. The package `__init__` imports nothing
   COM, so the rest stays importable anywhere.
2. **Lazy pywin32 import.** `win32com` is imported inside the adapter (and only when
   connecting), so the package imports cleanly without pywin32 present.
3. **SI units.** The SolidWorks API returns **metres** and **radians**; the adapter scales
   lengths ×1000 (→ mm) and angles ×180/π (→ deg) into the IR (`sw/units.py`).
4. **`out` parameters / variant arrays.** SolidWorks COM methods return variant arrays
   (e.g. `ISketchRelation.GetEntities`, `GetSketchSegments`); the adapter treats them as
   Python sequences.
5. **Read-only.** The exporter only reads feature definitions (`IFeature.GetDefinition`,
   `GetSpecificFeature2`); it never edits, suppresses, or rebuilds the model.
6. **Enum members by name, not magic ints.** Sketch-relation types
   (`ISketchRelation.GetRelationType` → `swConstraintType_e`) are resolved from SolidWorks'
   own `win32com.client.constants` by member name, so the mapping tracks the installed
   version rather than hardcoded integers; if the constants aren't available it falls back
   to inferring coincidence from meeting endpoints so profiles still close.

## How the model is read

- **Traversal**: `IModelDoc2.FirstFeature` + `IFeature.GetNextFeature`, dispatching on
  `IFeature.GetTypeName2` (`Extrusion`, `Revolution`, `Sweep`, `Blend`, `Fillet`, `Chamfer`,
  `Shell`, `Draft`, `HoleWzd`/`Hole`, `LPattern`, `CirPattern`, `MirrorPattern`, `RefPlane`,
  `ProfileFeature`).
- **Sketches**: `ISketch.GetSketchSegments` (line/arc/circle/ellipse/spline, sketch-local
  metres) + the plane frame from `ModelToSketchTransform`; **relations** via
  `ISketch.RelationManager.GetRelations`; **dimensions** via the sketch feature's display
  dimensions.
- **Parameters**: global-variable equations from `IEquationMgr`.
- **Assemblies**: `IAssemblyDoc.GetComponents` + `IComponent2.Transform2` /
  `GetModelDoc2`.
- **Dress-up selections**: edge/face geometric descriptors (ADR-0040) from B-rep vertices.

## Status of the `sw/` adapter

As with the NX exporter's adapter, the `sw/` modules cannot be exercised without a live
SolidWorks session, so they are **excluded from CI coverage** and marked `UNVERIFIED` —
their COM member shapes follow the documented API (help.solidworks.com) but need a real
SolidWorks run to confirm. The host-neutral core (model/translate/recipe/entry) is fully
tested and its output is round-tripped through the real `oblikovati-cli`. Anything the
adapter cannot map is recorded in the export report rather than emitted wrong.

## Sources

- SolidWorks API Help — `IModelDoc2.FirstFeature`, `IFeature.GetNextFeature` /
  `GetTypeName2` / `GetDefinition` / `GetSpecificFeature2`; `ISketch`, `ISketchSegment`,
  `ISketchRelationManager` / `ISketchRelation` (`GetRelationType` → `swConstraintType_e`,
  `GetEntities`); `IEquationMgr`; `IAssemblyDoc.GetComponents`, `IComponent2.Transform2`
  (help.solidworks.com).
- pywin32 (`win32com.client`) COM automation of `SldWorks.Application`.
- Community references on driving the SolidWorks API from Python via pywin32.
