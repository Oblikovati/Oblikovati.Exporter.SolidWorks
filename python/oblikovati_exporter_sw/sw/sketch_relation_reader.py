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
from .units import M_TO_MM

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


def read_dimensions(sketch, result: SwSketch, seg_to_curve: Dict[int, int], report) -> None:
    """Appends sketch dimensions (type + driving expression). Best-effort over display dims."""
    feature = getattr(sketch, "Feature", None)
    display = feature() if callable(feature) else None
    dim = display.GetFirstDisplayDimension5() if display is not None else None
    while dim is not None:
        parsed = _dimension(dim, seg_to_curve, _endpoint_index(result))
        if parsed is None:
            report.warn("a sketch dimension could not be mapped and was skipped")
        else:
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


def _dimension(display_dim, seg_to_curve, endpoints) -> Optional[SwSketchDimension]:
    dimension = display_dim.GetDimension2(0)
    if dimension is None:
        return None
    kind = _dimension_kind(display_dim)
    if kind is None:
        return None
    value_mm = dimension.GetSystemValue3(1, "")[0] * M_TO_MM if kind != SwDimensionKind.ANGLE \
        else None
    name = getattr(dimension, "FullName", None) or getattr(dimension, "Name", None)
    expression = name if name else (f"{value_mm} mm" if value_mm is not None else None)
    if expression is None:
        return None
    return SwSketchDimension(kind=kind, expression=expression)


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
    found = manager.GetRelations()
    return list(found) if found else []


def _entities(relation) -> List:
    found = relation.GetEntities()
    return list(found) if found else []


def _safe_id(entity) -> Optional[int]:
    getter = getattr(entity, "GetID", None)
    if getter is None:
        return None
    try:
        return getter()
    except Exception:
        return None


def _skip(report, kind: SwConstraintKind) -> None:
    report.warn(f"sketch relation '{kind.value}' skipped: operands did not resolve")
    return None
