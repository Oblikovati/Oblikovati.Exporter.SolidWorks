# SPDX-License-Identifier: GPL-2.0-only
"""Reads a part's feature history into IR features.

Traverses the tree with IModelDoc2.FirstFeature / IFeature.GetNextFeature, dispatches on
IFeature.GetTypeName2, and reads each feature through its type-specific definition
(IExtrudeFeatureData2, IFilletFeatureData2, ...). Selected edges/faces become geometric
descriptors (ADR-0040). A sketch-based feature resolves its profile sketch through the
feature's parents (falling back to the most recent sketch).

Every handler is defensive: because the SolidWorks COM member shapes are UNVERIFIED here,
a read that fails is reported and skipped rather than aborting the whole export. Done:
extrude, revolve, sweep, loft, fillet, chamfer, shell, draft, hole, linear/circular
pattern, mirror, datum plane. UNVERIFIED — needs a real SolidWorks session.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from ..model.dressup import SwChamfer, SwDraft, SwFillet, SwHole, SwShell
from ..model.feature import (
    SwCircularPattern,
    SwExtentDirection,
    SwExtrude,
    SwLoft,
    SwLoftSection,
    SwMirror,
    SwOperation,
    SwRectangularPattern,
    SwRevolve,
    SwSweep,
)
from ..model.sketch import SwCurveKind
from ..model.workfeature import SwWorkPlane
from . import geometry
from .units import M_TO_MM, RAD_TO_DEG, point_mm


def extract(model, document, sketch_index_by_name: Dict[str, int], report) -> None:
    name_to_index: Dict[str, int] = {}
    last_sketch_index = [-1]  # mutable cell: the most recent sketch, a profile fallback
    feature = model.FirstFeature()
    while feature is not None:
        if feature.GetTypeName2() == "ProfileFeature" and feature.Name in sketch_index_by_name:
            last_sketch_index[0] = sketch_index_by_name[feature.Name]
        produced = _read(feature, document, sketch_index_by_name, last_sketch_index, name_to_index, report)
        for nx in _as_list(produced):
            name_to_index[feature.Name] = len(document.features)
            document.features.append(nx)
        feature = feature.GetNextFeature()


def _read(feature, document, sketches, last_sketch, name_to_index, report):
    handler = _HANDLERS.get(feature.GetTypeName2())
    if handler is None:
        return None
    try:
        return handler(feature, document, sketches, last_sketch, name_to_index, report)
    except Exception as error:  # UNVERIFIED COM surface: degrade, don't abort the export
        report.warn(f"feature '{feature.Name}' ({feature.GetTypeName2()}) was skipped: {error}")
        return None


def _extrude(feature, document, sketches, last_sketch, _names, _report):
    data = feature.GetDefinition()
    sketch = _profile_sketch(feature, sketches, last_sketch)
    if sketch < 0:
        return None
    both = bool(getattr(data, "BothDirections", False))
    return SwExtrude(
        name=feature.Name,
        sketch_index=sketch,
        profile_index=0,
        operation=SwOperation.NEW_BODY,
        distance=data.GetDepth(True) * M_TO_MM,
        second_distance=data.GetDepth(False) * M_TO_MM if both else 0,
        direction=SwExtentDirection.SYMMETRIC if both else SwExtentDirection.POSITIVE,
    )


def _revolve(feature, document, sketches, last_sketch, _names, _report):
    data = feature.GetDefinition()
    sketch = _profile_sketch(feature, sketches, last_sketch)
    if sketch < 0:
        return None
    _mark_centerline(document.sketches[sketch])
    angle = getattr(data, "RevolveAngle", None)
    if angle is None and hasattr(data, "GetRevolutionAngle"):
        angle = data.GetRevolutionAngle(True)
    full = angle is None or abs(angle - 6.283185307179586) < 1e-6
    return SwRevolve(
        name=feature.Name, sketch_index=sketch, profile_index=0,
        operation=SwOperation.NEW_BODY, angle_degrees=0 if full else angle * RAD_TO_DEG,
    )


def _sweep(feature, document, sketches, last_sketch, _names, report):
    sketch_indices = _parent_sketches(feature, sketches)
    if len(sketch_indices) < 2:
        report.warn(f"sweep '{feature.Name}' needs a profile and a path sketch; skipped")
        return None
    profile, path_sketch = sketch_indices[0], sketch_indices[1]
    path = _sketch_polyline(document.sketches[path_sketch])
    if len(path) < 2:
        return None
    return SwSweep(
        name=feature.Name, profile_sketch_index=profile, profile_index=0,
        path=path, operation=SwOperation.NEW_BODY,
    )


def _loft(feature, document, sketches, _last, _names, report):
    sketch_indices = _parent_sketches(feature, sketches)
    if len(sketch_indices) < 2:
        report.warn(f"loft '{feature.Name}' needs at least two section sketches; skipped")
        return None
    loft = SwLoft(name=feature.Name, operation=SwOperation.NEW_BODY)
    for index in sketch_indices:
        loft.sections.append(SwLoftSection(sketch_index=index, profile_index=0))
    return loft


def _fillet(feature, _document, _sketches, _last, _names, _report):
    data = feature.GetDefinition()
    fillet = SwFillet(name=feature.Name, radius_mm=_radius(data) * M_TO_MM)
    for edge in _edges(data):
        fillet.edges.append(geometry.edge_descriptor(edge))
    return fillet


def _chamfer(feature, _document, _sketches, _last, _names, _report):
    data = feature.GetDefinition()
    distance = getattr(data, "ChamferDistance", None) or getattr(data, "Distance", 0)
    chamfer = SwChamfer(name=feature.Name, distance_mm=distance * M_TO_MM)
    for edge in _edges(data):
        chamfer.edges.append(geometry.edge_descriptor(edge))
    return chamfer


def _shell(feature, _document, _sketches, _last, _names, _report):
    data = feature.GetDefinition()
    shell = SwShell(name=feature.Name, thickness_mm=getattr(data, "Thickness", 0) * M_TO_MM)
    for face in _faces(data, ("GetFacesRemoved", "FacesRemoved")):
        shell.removed_faces.append(geometry.face_descriptor(face))
    return shell


def _draft(feature, _document, _sketches, _last, _names, _report):
    data = feature.GetDefinition()
    pull = getattr(data, "GetDirectionOfPull", None)
    direction = _vec3(pull()) if callable(pull) else [0.0, 0.0, 1.0]
    draft = SwDraft(name=feature.Name, angle_degrees=getattr(data, "DraftAngle", 0) * RAD_TO_DEG, pull=direction)
    for face in _faces(data, ("GetFacesToDraft", "GetFaces")):
        draft.faces.append(geometry.face_descriptor(face))
    return draft


def _hole(feature, _document, _sketches, _last, _names, _report):
    data = feature.GetDefinition()
    faces = _faces(data, ("GetSketchFaces", "GetFaces"))
    placement = geometry.face_descriptor(faces[0]) if faces else geometry.face_descriptor(None)
    holes: List[SwHole] = []
    for center in _hole_centers(data):
        holes.append(
            SwHole(
                name=feature.Name, placement_face=placement,
                diameter_mm=getattr(data, "Diameter", 0) * M_TO_MM,
                depth_mm=getattr(data, "Depth", 0) * M_TO_MM,
                through_all=bool(getattr(data, "ThroughAll", False)),
                center=center,
            )
        )
    return holes


def _linear_pattern(feature, _document, _sketches, _last, name_to_index, report):
    data = feature.GetDefinition()
    sources = _pattern_sources(data, name_to_index)
    if not sources:
        return None
    pattern = SwRectangularPattern(
        name=feature.Name, source_feature_indices=sources,
        count_x=int(getattr(data, "D1TotalInstances", 1)),
        count_y=int(getattr(data, "D2TotalInstances", 1)),
        step_x=_axis_step(data, "D1"), step_y=_axis_step(data, "D2"),
    )
    return pattern


def _circular_pattern(feature, _document, _sketches, _last, name_to_index, report):
    data = feature.GetDefinition()
    sources = _pattern_sources(data, name_to_index)
    if not sources:
        return None
    spacing = getattr(data, "Spacing", 0)  # total angle (rad) when not equal-spaced
    return SwCircularPattern(
        name=feature.Name, source_feature_indices=sources,
        count=int(getattr(data, "TotalInstances", 1)),
        angle_degrees=spacing * RAD_TO_DEG,
        axis_point=[0.0, 0.0, 0.0], axis_dir=[0.0, 0.0, 1.0],
    )


def _mirror(feature, _document, _sketches, _last, name_to_index, report):
    data = feature.GetDefinition()
    sources = _pattern_sources(data, name_to_index)
    if not sources:
        return None
    return SwMirror(
        name=feature.Name, source_feature_indices=sources,
        plane_origin=[0.0, 0.0, 0.0], plane_normal=[1.0, 0.0, 0.0],
    )


def _datum_plane(feature, document, _sketches, _last, _names, _report):
    # A reference plane → a fixed-frame work plane. The solved frame needs the plane's
    # transform (a live-SolidWorks refinement); default to a world-aligned frame at origin.
    document.work_planes.append(SwWorkPlane(name=feature.Name))
    return None  # work planes are a separate IR list, not history features


_HANDLERS = {
    "Extrusion": _extrude,
    "Revolution": _revolve,
    "Sweep": _sweep,
    "Blend": _loft,
    "Fillet": _fillet,
    "Chamfer": _chamfer,
    "Shell": _shell,
    "Draft": _draft,
    "HoleWzd": _hole,
    "Hole": _hole,
    "LPattern": _linear_pattern,
    "CirPattern": _circular_pattern,
    "MirrorPattern": _mirror,
    "RefPlane": _datum_plane,
}


def _profile_sketch(feature, sketches, last_sketch) -> int:
    for parent in _parents(feature):
        if parent.GetTypeName2() == "ProfileFeature" and parent.Name in sketches:
            return sketches[parent.Name]
    return last_sketch[0]


def _parent_sketches(feature, sketches) -> List[int]:
    indices = []
    for parent in _parents(feature):
        if parent.GetTypeName2() == "ProfileFeature" and parent.Name in sketches:
            indices.append(sketches[parent.Name])
    return indices


def _parents(feature) -> List:
    getter = getattr(feature, "GetParents", None)
    found = getter() if callable(getter) else None
    return list(found) if found else []


def _mark_centerline(sketch) -> None:
    for curve in sketch.curves:
        if curve.kind == SwCurveKind.LINE and curve.construction:
            curve.centerline = True
            return


def _sketch_polyline(sketch) -> List[List[float]]:
    # The path sketch's curves as a model-space polyline. Lines contribute their endpoints
    # mapped through the sketch frame; curved guides are a live-SolidWorks refinement.
    points: List[List[float]] = []
    origin, xaxis, yaxis = sketch.origin, sketch.xaxis, sketch.yaxis
    for curve in sketch.curves:
        if curve.kind != SwCurveKind.LINE:
            continue
        for xy in (curve.start, curve.end):
            world = [origin[i] + xy[0] * xaxis[i] + xy[1] * yaxis[i] for i in range(3)]
            if not points or any(abs(points[-1][i] - world[i]) > 1e-6 for i in range(3)):
                points.append(world)
    return points


def _radius(data) -> float:
    for name in ("DefaultRadius", "Radius"):
        value = getattr(data, name, None)
        if value:
            return value
    return 0.0


def _edges(data) -> List:
    for name in ("GetEdges", "Edges"):
        accessor = getattr(data, name, None)
        found = accessor() if callable(accessor) else accessor
        if found:
            return list(found)
    return []


def _faces(data, names) -> List:
    for name in names:
        accessor = getattr(data, name, None)
        found = accessor() if callable(accessor) else accessor
        if found:
            return list(found)
    return []


def _hole_centers(data) -> List:
    accessor = getattr(data, "GetHolePositions", None)
    raw = accessor() if callable(accessor) else None
    if not raw:
        return [None]  # drill at the placement-face centroid
    centers = []
    for i in range(0, len(raw) - 2, 3):
        centers.append([raw[i] * M_TO_MM, raw[i + 1] * M_TO_MM, raw[i + 2] * M_TO_MM])
    return centers if centers else [None]


def _pattern_sources(data, name_to_index) -> List[int]:
    accessor = getattr(data, "GetPatternFeatureArray", None) or getattr(data, "GetSeedFeatures", None)
    found = accessor() if callable(accessor) else None
    resolved = []
    for seed in (found or []):
        index = name_to_index.get(getattr(seed, "Name", None))
        if index is not None:
            resolved.append(index)
    return resolved


def _axis_step(data, prefix: str) -> List[float]:
    spacing = getattr(data, f"{prefix}Spacing", 0) * M_TO_MM
    return [spacing, 0.0, 0.0]


def _vec3(values) -> List[float]:
    return [values[0], values[1], values[2]] if values else [0.0, 0.0, 1.0]


def _as_list(produced) -> List:
    if produced is None:
        return []
    return produced if isinstance(produced, list) else [produced]
