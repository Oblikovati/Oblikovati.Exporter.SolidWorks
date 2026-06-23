# SPDX-License-Identifier: GPL-2.0-only
"""SolidWorks-neutral sketch IR: a plane, curves, geometric constraints and dimensions.

All lengths are in MILLIMETRES (the IR contract). The translator turns this into
Oblikovati's shared-point sketch model.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import List


class SwCurveKind(enum.Enum):
    LINE = "line"
    CIRCLE = "circle"
    ARC = "arc"
    ELLIPSE = "ellipse"
    ELLIPTICAL_ARC = "ellipticalArc"
    SPLINE = "spline"


class SwCurvePointRole(enum.Enum):
    """Which defining point of a curve a constraint/dimension refers to."""

    START = "start"
    END = "end"
    CENTER = "center"


@dataclass(frozen=True)
class SwPointRef:
    """A reference to one defining point of a curve (e.g. a line's end point)."""

    curve_id: int
    role: SwCurvePointRole


@dataclass
class SwCurve:
    """One sketch curve. Coordinates are 2D in sketch space (mm).

    Per kind: line uses start/end; circle uses center/radius; arc uses center/start/end
    plus ccw; ellipse/elliptical-arc use center + major_axis (unit direction) +
    major_radius/minor_radius (mm), and the arc adds start_angle/end_angle (radians);
    a spline uses ``spline_points`` (its ordered defining points) plus closed/fit.
    """

    id: int = 0
    kind: SwCurveKind = SwCurveKind.LINE
    start: List[float] = field(default_factory=lambda: [0.0, 0.0])
    end: List[float] = field(default_factory=lambda: [0.0, 0.0])
    center: List[float] = field(default_factory=lambda: [0.0, 0.0])
    radius: float = 0.0
    ccw: bool = False
    construction: bool = False
    # A line that acts as an axis (excluded from profiles; used as a revolve axis).
    centerline: bool = False
    # Ellipse / elliptical-arc.
    major_axis: List[float] = field(default_factory=lambda: [1.0, 0.0])
    major_radius: float = 0.0
    minor_radius: float = 0.0
    start_angle: float = 0.0
    end_angle: float = 0.0
    # Spline: ordered 2D defining points (sketch space, mm); closed/through-fit flags.
    spline_points: List[List[float]] = field(default_factory=list)
    closed: bool = False
    fit: bool = False


class SwConstraintKind(enum.Enum):
    COINCIDENT = "coincident"
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"
    PARALLEL = "parallel"
    PERPENDICULAR = "perpendicular"
    COLLINEAR = "collinear"
    EQUAL_LENGTH = "equalLength"
    CONCENTRIC = "concentric"
    EQUAL_RADIUS = "equalRadius"
    TANGENT = "tangent"
    POINT_ON_LINE = "pointOnLine"
    MIDPOINT = "midpoint"
    FIX = "fix"
    SYMMETRY = "symmetry"
    GROUND = "ground"
    SMOOTH = "smooth"


@dataclass
class SwSketchConstraint:
    """One geometric constraint. ``points`` carries point-ref operands; ``curves`` carries curve ids."""

    kind: SwConstraintKind = SwConstraintKind.COINCIDENT
    points: List[SwPointRef] = field(default_factory=list)
    curves: List[int] = field(default_factory=list)


class SwDimensionKind(enum.Enum):
    DISTANCE = "distance"
    RADIUS = "radius"
    DIAMETER = "diameter"
    ANGLE = "angle"


@dataclass
class SwSketchDimension:
    """One dimensional constraint. ``expression`` drives it; ``driven`` measures instead."""

    kind: SwDimensionKind = SwDimensionKind.DISTANCE
    points: List[SwPointRef] = field(default_factory=list)
    curves: List[int] = field(default_factory=list)
    expression: str = ""
    driven: bool = False


@dataclass
class SwSketch:
    """An SolidWorks sketch in SolidWorks-neutral terms: a plane plus curves, constraints and dimensions."""

    name: str = ""
    origin: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    xaxis: List[float] = field(default_factory=lambda: [1.0, 0.0, 0.0])
    yaxis: List[float] = field(default_factory=lambda: [0.0, 1.0, 0.0])
    curves: List[SwCurve] = field(default_factory=list)
    constraints: List[SwSketchConstraint] = field(default_factory=list)
    dimensions: List[SwSketchDimension] = field(default_factory=list)
