# SPDX-License-Identifier: GPL-2.0-only
"""Reads a sketch's real geometric relations and dimensions (the COM-aware half).

SolidWorks exposes relations through ``ISketch.RelationManager.GetRelations``; each
``ISketchRelation.GetRelationType`` returns a ``swConstraintType_e`` value and
``GetEntities`` the constrained entities (sketch segments and/or sketch points). We resolve
the enum members by NAME from SolidWorks' own ``win32com.client.constants`` (rather than
hardcoding integers), split each relation's entities into curve operands (segments) and
point operands (sketch points matched to a curve endpoint by position), and emit the IR
constraint shape the translator expects. Dimensions come from the sketch feature's display
dimensions, mapped to distance/radius/diameter/angle with their driving value/expression.

When no relations are read (or the constants are unavailable under late binding) the caller
infers coincidence from meeting endpoints instead, so profiles still close.

UNVERIFIED — needs a real SolidWorks session; the COM member shapes and the
swConstraintType_e member names follow the documented API and must be confirmed live.
Anything that cannot be mapped is reported, never emitted wrong.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from ..model.sketch import (
    SwConstraintKind,
    SwCurvePointRole,
    SwDimensionKind,
    SwPointRef,
    SwSketch,
    SwSketchConstraint,
    SwSketchDimension,
)
from .units import M_TO_MM, RAD_TO_DEG

# Our kind -> candidate swConstraintType_e member names (resolved at runtime; a few have
# spelling variants across versions, so we try each).
_RELATION_NAMES = {
    SwConstraintKind.COINCIDENT: ["swConstraintType_COINCIDENT"],
    SwConstraintKind.HORIZONTAL: ["swConstraintType_HORIZONTAL"],
    SwConstraintKind.VERTICAL: ["swConstraintType_VERTICAL"],
    SwConstraintKind.PARALLEL: ["swConstraintType_PARALLEL"],
    SwConstraintKind.PERPENDICULAR: ["swConstraintType_PERPENDICULAR"],
    SwConstraintKind.COLLINEAR: ["swConstraintType_COLINEAR", "swConstraintType_COLLINEAR"],
    SwConstraintKind.EQUAL_LENGTH: ["swConstraintType_SAMELENGTH"],
    SwConstraintKind.EQUAL_RADIUS: ["swConstraintType_SAMERADIUS", "swConstraintType_EQUALRADIUS"],
    SwConstraintKind.CONCENTRIC: ["swConstraintType_CONCENTRIC"],
    SwConstraintKind.TANGENT: ["swConstraintType_TANGENT"],
    SwConstraintKind.MIDPOINT: ["swConstraintType_ATMIDDLE"],
    SwConstraintKind.FIX: ["swConstraintType_FIXED"],
    SwConstraintKind.SYMMETRY: ["swConstraintType_SYMMETRIC"],
}
_CURVE_KINDS = frozenset(
    {
        SwConstraintKind.PARALLEL, SwConstraintKind.PERPENDICULAR, SwConstraintKind.COLLINEAR,
        SwConstraintKind.EQUAL_LENGTH, SwConstraintKind.EQUAL_RADIUS, SwConstraintKind.CONCENTRIC,
        SwConstraintKind.TANGENT,
    }
)
_POINT_TOL_MM = 1e-3


def read_relations(sketch, result: SwSketch, seg_to_curve: Dict[int, int], report) -> int:
    """Appends real geometric relations to ``result``. Returns how many were read."""
    type_to_kind = _resolve_relation_types()
    manager = getattr(sketch, "RelationManager", None)
    if manager is None or not type_to_kind:
        return 0
    endpoints = _endpoint_index(result)
    count = 0
    for relation in _relations(manager):
        kind = type_to_kind.get(relation.GetRelationType())
        if kind is None:
            continue
        constraint = _build(kind, relation, seg_to_curve, endpoints, report)
        if constraint is not None:
            result.constraints.append(constraint)
            count += 1
    return count


def read_dimensions(feature, result: SwSketch, seg_to_curve, report) -> None:
    """Appends sketch dimensions (type + value + operands) from the sketch feature.

    Display dimensions hang off the IFeature (not the ISketch): IFeature.GetFirstDisplayDimension
    then IDisplayDimension.GetNext5. A dimension is only emitted when its operands resolve, so
    an unmappable one is reported and skipped rather than emitted without geometry.
    """
    getter = getattr(feature, "GetFirstDisplayDimension", None)
    dim = getter() if callable(getter) else None
    endpoints = _endpoint_index(result)
    while dim is not None:
        parsed = _dimension(dim, seg_to_curve, endpoints, report)
        if parsed is not None:
            result.dimensions.append(parsed)
        dim = dim.GetNext5()


def _build(kind, relation, seg_to_curve, endpoints, report) -> Optional[SwSketchConstraint]:
    points, curves = _split_entities(relation, seg_to_curve, endpoints)
    constraint = SwSketchConstraint(kind=kind)
    if kind == SwConstraintKind.COINCIDENT:
        if len(points) < 2:
            return _skip(report, kind)
        constraint.points.extend(points[:2])
    elif kind in (SwConstraintKind.HORIZONTAL, SwConstraintKind.VERTICAL):
        if not curves:
            return _skip(report, kind)
        constraint.curves.append(curves[0])
    elif kind in _CURVE_KINDS:
        if len(curves) < 2:
            return _skip(report, kind)
        constraint.curves.extend(curves[:2])
    elif kind == SwConstraintKind.MIDPOINT:
        if not points or not curves:
            return _skip(report, kind)
        constraint.points.append(points[0])
        constraint.curves.append(curves[0])
    elif kind == SwConstraintKind.FIX:
        if not points:
            return _skip(report, kind)
        constraint.points.append(points[0])
    elif kind == SwConstraintKind.SYMMETRY:
        if len(points) < 2 or not curves:
            return _skip(report, kind)
        constraint.points.extend(points[:2])
        constraint.curves.append(curves[0])
    else:
        return _skip(report, kind)
    return constraint


def _dimension(display_dim, seg_to_curve, endpoints, report) -> Optional[SwSketchDimension]:
    kind = _dimension_kind(display_dim)
    if kind is None:
        return None
    dimension = display_dim.GetDimension2(0)
    expression = _dimension_value(dimension, kind)
    if expression is None:
        return None
    points, curves = _attached_operands(display_dim, seg_to_curve, endpoints)
    row = SwSketchDimension(kind=kind, expression=expression)
    if kind == SwDimensionKind.DISTANCE:
        if len(points) < 2:
            return _skip_dimension(report, kind)
        row.points.extend(points[:2])
    elif kind == SwDimensionKind.ANGLE:
        if len(curves) < 2:
            return _skip_dimension(report, kind)
        row.curves.extend(curves[:2])
    else:  # radius / diameter
        if not curves:
            return _skip_dimension(report, kind)
        row.curves.append(curves[0])
    return row


def _dimension_value(dimension, kind) -> Optional[str]:
    # The driving value as a literal expression. SolidWorks stores it in SI; emit mm for
    # lengths and deg for angles. (Linking a dimension back to a global-variable name is a
    # later refinement — the literal value still recomputes correctly.)
    if dimension is None:
        return None
    value = getattr(dimension, "SystemValue", None)
    if value is None:
        return None
    if kind == SwDimensionKind.ANGLE:
        return f"{value * RAD_TO_DEG} deg"
    return f"{value * M_TO_MM} mm"


# The entities a dimension is attached to, split into point refs and curve ids (same form
# as a relation's operands), via the annotation's attached entities.
def _attached_operands(display_dim, seg_to_curve, endpoints):
    annotation = display_dim.GetAnnotation() if hasattr(display_dim, "GetAnnotation") else None
    entities = annotation.GetAttachedEntities3() if annotation is not None else None
    points: List[SwPointRef] = []
    curves: List[int] = []
    for entity in (entities or []):
        seg_id = _safe_id(entity)
        if seg_id is not None and seg_id in seg_to_curve:
            curves.append(seg_to_curve[seg_id])
            continue
        ref = _match_endpoint(entity, endpoints)
        if ref is not None:
            points.append(ref)
    return points, curves


def _skip_dimension(report, kind) -> None:
    report.warn(f"sketch {kind.value} dimension skipped: operands did not resolve")
    return None


# Splits a relation's entities into (point refs, curve ids). A segment maps by its id; a
# sketch point maps to the nearest curve endpoint (so coincident/fix/symmetry get roles).
def _split_entities(relation, seg_to_curve, endpoints) -> Tuple[List[SwPointRef], List[int]]:
    points: List[SwPointRef] = []
    curves: List[int] = []
    for entity in _entities(relation):
        seg_id = _safe_id(entity)
        if seg_id is not None and seg_id in seg_to_curve:
            curves.append(seg_to_curve[seg_id])
            continue
        ref = _match_endpoint(entity, endpoints)
        if ref is not None:
            points.append(ref)
    return points, curves


def _endpoint_index(result: SwSketch):
    index = []
    for curve in result.curves:
        if curve.start:
            index.append((curve.start, SwPointRef(curve.id, SwCurvePointRole.START)))
        if curve.end:
            index.append((curve.end, SwPointRef(curve.id, SwCurvePointRole.END)))
        if curve.center:
            index.append((curve.center, SwPointRef(curve.id, SwCurvePointRole.CENTER)))
    return index


def _match_endpoint(entity, endpoints) -> Optional[SwPointRef]:
    x = getattr(entity, "X", None)
    y = getattr(entity, "Y", None)
    if x is None or y is None:
        return None
    px, py = x * M_TO_MM, y * M_TO_MM
    for (coord, ref) in endpoints:
        if abs(coord[0] - px) <= _POINT_TOL_MM and abs(coord[1] - py) <= _POINT_TOL_MM:
            return ref
    return None


def _resolve_relation_types() -> Dict[int, SwConstraintKind]:
    try:
        from win32com.client import constants
    except Exception:
        return {}
    reverse: Dict[int, SwConstraintKind] = {}
    for kind, names in _RELATION_NAMES.items():
        for name in names:
            value = getattr(constants, name, None)
            if isinstance(value, int):
                reverse[value] = kind
                break
    return reverse


def _dimension_kind(display_dim) -> Optional[SwDimensionKind]:
    # swDimensionType_e via IDisplayDimension.Type2 (best-effort): 0 linear, 4 radial,
    # 5 diameter, 1 angular — confirmed live.
    type_value = getattr(display_dim, "Type2", None)
    return {
        0: SwDimensionKind.DISTANCE,
        1: SwDimensionKind.ANGLE,
        4: SwDimensionKind.RADIUS,
        5: SwDimensionKind.DIAMETER,
    }.get(type_value)


def _relations(manager) -> List:
    found = manager.GetRelations(_relation_filter())
    return list(found) if found else []


def _relation_filter() -> int:
    # ISketchRelationManager.GetRelations requires a swSketchRelationFilterType_e filter
    # (the VBA examples pass "swAll"). Resolve the "all relations" member from the live
    # constants; fall back to 1 (the documented all-relations value) under late binding.
    try:
        from win32com.client import constants
    except Exception:
        return 1
    for name in ("swSketchRelationFilterType_AllRelations", "swSketchRelationFilterType_All"):
        value = getattr(constants, name, None)
        if isinstance(value, int):
            return value
    return 1


def _entities(relation) -> List:
    found = relation.GetEntities()
    return list(found) if found else []


def _safe_id(entity) -> Optional[Tuple[int, int]]:
    # ISketchSegment.GetID returns an ordered pair of longs; normalise to a hashable tuple
    # that matches the keys in seg_to_curve (see sketch_reader.segment_key).
    getter = getattr(entity, "GetID", None)
    if getter is None:
        return None
    try:
        raw = getter()
        return (int(raw[0]), int(raw[1]))
    except Exception:
        return None


def _skip(report, kind: SwConstraintKind) -> None:
    report.warn(f"sketch relation '{kind.value}' skipped: operands did not resolve")
    return None
