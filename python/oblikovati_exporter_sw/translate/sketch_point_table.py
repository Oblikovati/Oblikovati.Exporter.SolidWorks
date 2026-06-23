# SPDX-License-Identifier: GPL-2.0-only
"""Allocates one distinct recipe point per curve endpoint/center.

This mirrors how the Oblikovati engine itself serializes sketches: each curve keeps its
own points and coincidence is expressed by ``coincident`` CONSTRAINTS, not by sharing
ids (confirmed by round-tripping an engine-authored rectangle — merging endpoints into
shared ids instead yields zero detected profiles). Coordinates convert from the IR's
millimetres to the recipe's centimetre database unit.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from ..model.sketch import SwCurve, SwCurveKind, SwCurvePointRole, SwPointRef, SwSketch
from ..recipe.sketch import PointData
from .id_allocator import IdAllocator
from .units import MM_TO_CM

_Slot = Tuple[int, SwCurvePointRole]


class SketchPointTable:
    def __init__(self) -> None:
        self._slot_to_point_id: Dict[_Slot, int] = {}
        self._spline_point_ids: Dict[int, List[int]] = {}
        self._points: List[PointData] = []

    @property
    def points(self) -> List[PointData]:
        return self._points

    def point_id(self, reference: SwPointRef) -> int:
        return self._slot_to_point_id[(reference.curve_id, reference.role)]

    def spline_point_ids(self, curve_id: int) -> List[int]:
        return self._spline_point_ids[curve_id]

    def build(self, sketch: SwSketch, ids: IdAllocator) -> None:
        for curve in sketch.curves:
            if curve.kind == SwCurveKind.SPLINE:
                self._build_spline(curve, ids)
                continue
            for role in _roles_of(curve.kind):
                point_id = ids.next()
                self._slot_to_point_id[(curve.id, role)] = point_id
                xy = _coord_of(curve, role)
                self._points.append(PointData(id=point_id, x=xy[0] * MM_TO_CM, y=xy[1] * MM_TO_CM))

    def _build_spline(self, curve: SwCurve, ids: IdAllocator) -> None:
        point_ids: List[int] = []
        for xy in curve.spline_points:
            point_id = ids.next()
            point_ids.append(point_id)
            self._points.append(PointData(id=point_id, x=xy[0] * MM_TO_CM, y=xy[1] * MM_TO_CM))
        self._spline_point_ids[curve.id] = point_ids


def _coord_of(curve: SwCurve, role: SwCurvePointRole) -> List[float]:
    if role == SwCurvePointRole.START:
        return curve.start
    if role == SwCurvePointRole.END:
        return curve.end
    return curve.center


def _roles_of(kind: SwCurveKind) -> List[SwCurvePointRole]:
    if kind == SwCurveKind.LINE:
        return [SwCurvePointRole.START, SwCurvePointRole.END]
    if kind in (SwCurveKind.CIRCLE, SwCurveKind.ELLIPSE, SwCurveKind.ELLIPTICAL_ARC):
        return [SwCurvePointRole.CENTER]
    # Arc.
    return [SwCurvePointRole.CENTER, SwCurvePointRole.START, SwCurvePointRole.END]
