# SPDX-License-Identifier: GPL-2.0-only
"""Reads a part's sketches into the IR: geometry, real relations, real dimensions.

A SolidWorks sketch feature (type name ``ProfileFeature``) yields an ISketch whose
``GetSketchSegments`` gives lines, arcs/circles, ellipses and splines in sketch-local
coordinates (metres). The plane frame (origin + in-plane axes, model space) comes from the
sketch's ModelToSketchTransform. Real geometric relations and dimensions come from
``sketch_relation_reader``; when no relations are read, coincidence is inferred from
meeting line endpoints so profiles still close.

UNVERIFIED: needs a real SolidWorks session (member shapes follow the documented COM API).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from ..model.sketch import (
    SwConstraintKind,
    SwCurve,
    SwCurveKind,
    SwCurvePointRole,
    SwPointRef,
    SwSketch,
    SwSketchConstraint,
)
from . import sketch_relation_reader
from .units import M_TO_MM

# swSketchSegments_e
_SEG_LINE = 0
_SEG_ARC = 1
_SEG_ELLIPSE = 2
_SEG_SPLINE = 3
_COINCIDENCE_TOL = 1e-4  # mm
_FULL_TOL = 1e-6


def extract(model, document, sketch_index_by_name: Dict[str, int], report) -> None:
    _enable_feature_dimensions(model)  # so IFeature.GetFirstDisplayDimension exposes dims
    feature = model.FirstFeature()
    while feature is not None:
        if feature.GetTypeName2() == "ProfileFeature":
            sketch = feature.GetSpecificFeature2()
            extracted, seg_to_curve = _read_one(sketch, feature.Name)
            if extracted is not None:
                read = sketch_relation_reader.read_relations(sketch, extracted, seg_to_curve, report)
                if read == 0:
                    _infer_coincidences(extracted)
                sketch_relation_reader.read_dimensions(feature, extracted, seg_to_curve, report)
                sketch_index_by_name[feature.Name] = len(document.sketches)
                document.sketches.append(extracted)
        feature = feature.GetNextFeature()


def _read_one(sketch, name: str) -> Tuple[Optional[SwSketch], Dict[Tuple[int, int], int]]:
    frame = _frame_of(sketch)
    result = SwSketch(name=name, origin=frame[0], xaxis=frame[1], yaxis=frame[2])
    seg_to_curve: Dict[Tuple[int, int], int] = {}  # SolidWorks segment id (i1, i2) -> IR curve id

    next_id = 1
    for segment in sketch.GetSketchSegments():
        curve = _curve_of(segment, next_id)
        if curve is None:
            continue
        result.curves.append(curve)
        seg_to_curve[segment_key(segment)] = curve.id
        next_id += 1

    if not result.curves:
        return None, {}
    return result, seg_to_curve


def segment_key(segment) -> Tuple[int, int]:
    """A sketch segment's identity. ISketchSegment.GetID returns an ordered pair of longs
    (unique per element type within a sketch); use it as a hashable key."""
    raw = segment.GetID()
    return (int(raw[0]), int(raw[1]))


def _enable_feature_dimensions(model) -> None:
    # swUserPreferenceToggle_e.swDisplayFeatureDimensions = 14; a feature's display
    # dimensions are only reachable when this is on. Best-effort, never blocks the export.
    try:
        model.SetUserPreferenceToggle(14, True)
    except Exception:  # pragma: no cover - live-only path
        pass


def _curve_of(segment, curve_id: int) -> Optional[SwCurve]:
    kind = segment.GetType()
    construction = bool(getattr(segment, "ConstructionGeometry", False))
    if kind == _SEG_LINE:
        return SwCurve(
            id=curve_id, kind=SwCurveKind.LINE,
            start=_xy(segment.GetStartPoint2()), end=_xy(segment.GetEndPoint2()),
            construction=construction,
        )
    if kind == _SEG_ARC:
        return _arc_curve(segment, curve_id, construction)
    if kind == _SEG_ELLIPSE:
        return _ellipse_curve(segment, curve_id, construction)
    if kind == _SEG_SPLINE:
        points = [_xy(p) for p in _spline_points(segment)]
        return SwCurve(id=curve_id, kind=SwCurveKind.SPLINE, spline_points=points,
                       fit=True, construction=construction)
    return None


def _arc_curve(arc, curve_id: int, construction: bool) -> SwCurve:
    center = _xy(arc.GetCenterPoint2())
    start = _xy(arc.GetStartPoint2())
    end = _xy(arc.GetEndPoint2())
    radius = arc.GetRadius() * M_TO_MM
    if _close2(start, end):  # SolidWorks models a full circle as a closed arc
        return SwCurve(id=curve_id, kind=SwCurveKind.CIRCLE, center=center, radius=radius,
                       construction=construction)
    return SwCurve(id=curve_id, kind=SwCurveKind.ARC, center=center, start=start, end=end,
                   ccw=True, construction=construction)


def _ellipse_curve(ellipse, curve_id: int, construction: bool) -> SwCurve:
    center = _xy(ellipse.GetCenterPoint2())
    major = _xy(ellipse.GetMajorPoint2())
    minor = _xy(ellipse.GetMinorPoint2())
    major_radius = math.hypot(major[0] - center[0], major[1] - center[1])
    minor_radius = math.hypot(minor[0] - center[0], minor[1] - center[1])
    axis = _unit2([major[0] - center[0], major[1] - center[1]])
    start = _xy(ellipse.GetStartPoint2())
    end = _xy(ellipse.GetEndPoint2())
    if _close2(start, end):
        return SwCurve(id=curve_id, kind=SwCurveKind.ELLIPSE, center=center, major_axis=axis,
                       major_radius=major_radius, minor_radius=minor_radius, construction=construction)
    return SwCurve(id=curve_id, kind=SwCurveKind.ELLIPTICAL_ARC, center=center, major_axis=axis,
                   major_radius=major_radius, minor_radius=minor_radius, construction=construction)


def _spline_points(spline) -> List:
    points = spline.GetPoints2() if hasattr(spline, "GetPoints2") else []
    # GetPoints2 returns a flat [x,y,z,...] array; group into point-like objects.
    grouped = []
    for i in range(0, len(points) - 2, 3):
        grouped.append(_Triple(points[i], points[i + 1], points[i + 2]))
    return grouped


class _Triple:
    def __init__(self, x, y, z) -> None:
        self.X, self.Y, self.Z = x, y, z


# The plane frame (origin + in-plane unit axes, model space mm) from the sketch transform.
# ArrayData layout: [0..8] rotation (model->sketch), [9..11] translation, [12] scale.
def _frame_of(sketch) -> Tuple[List[float], List[float], List[float]]:
    default = ([0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0])
    transform = getattr(sketch, "ModelToSketchTransform", None)
    if transform is None:
        return default
    data = list(transform.ArrayData)
    if len(data) < 12:
        return default
    r = data[0:9]
    t = data[9:12]
    # sketch->model rotation is the transpose; sketch axes in model = rows of R.
    xaxis = [r[0], r[1], r[2]]
    yaxis = [r[3], r[4], r[5]]
    # model-space sketch origin = -R^T t.
    origin = [
        -(r[0] * t[0] + r[3] * t[1] + r[6] * t[2]) * M_TO_MM,
        -(r[1] * t[0] + r[4] * t[1] + r[7] * t[2]) * M_TO_MM,
        -(r[2] * t[0] + r[5] * t[1] + r[8] * t[2]) * M_TO_MM,
    ]
    return origin, xaxis, yaxis


# Emit a coincident constraint for each pair of line endpoints that meet (fallback).
def _infer_coincidences(sketch: SwSketch) -> None:
    slots = []
    for curve in sketch.curves:
        if curve.kind != SwCurveKind.LINE:
            continue
        slots.append((SwPointRef(curve.id, SwCurvePointRole.START), curve.start))
        slots.append((SwPointRef(curve.id, SwCurvePointRole.END), curve.end))
    for i in range(len(slots)):
        for j in range(i + 1, len(slots)):
            if slots[i][0].curve_id == slots[j][0].curve_id:
                continue
            if _close2(slots[i][1], slots[j][1]):
                constraint = SwSketchConstraint(kind=SwConstraintKind.COINCIDENT)
                constraint.points.append(slots[i][0])
                constraint.points.append(slots[j][0])
                sketch.constraints.append(constraint)


def _xy(point) -> List[float]:
    return [point.X * M_TO_MM, point.Y * M_TO_MM]


def _unit2(v: List[float]) -> List[float]:
    length = math.hypot(v[0], v[1])
    return [1.0, 0.0] if length == 0 else [v[0] / length, v[1] / length]


def _close2(a: List[float], b: List[float]) -> bool:
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= _COINCIDENCE_TOL
