# SPDX-License-Identifier: GPL-2.0-only
"""SolidWorks-neutral dress-up IR (fillet/chamfer/shell/draft/hole) + geometric descriptors.

The adapter computes descriptors from SolidWorks edges/faces; Oblikovati binds them to body
edges/faces on recompute (ADR-0040), so the exporter needs no Oblikovati lineage keys.
Lengths are millimetres (the IR contract).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from .feature import SwFeature


@dataclass
class SwEdgeDescriptor:
    """A geometric edge descriptor: midpoint + direction in model space (mm)."""

    midpoint: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    direction: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])


@dataclass
class SwFaceDescriptor:
    """A geometric face descriptor: centroid + outward normal (mm / unit)."""

    centroid: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    normal: List[float] = field(default_factory=lambda: [0.0, 0.0, 1.0])


@dataclass
class SwFillet(SwFeature):
    """A fillet rounding the given edges to ``radius_mm``."""

    edges: List[SwEdgeDescriptor] = field(default_factory=list)
    radius_mm: float = 0.0


@dataclass
class SwChamfer(SwFeature):
    """A chamfer bevelling the given edges by ``distance_mm`` (equal distance)."""

    edges: List[SwEdgeDescriptor] = field(default_factory=list)
    distance_mm: float = 0.0


@dataclass
class SwShell(SwFeature):
    """A shell hollowing the body, removing the given faces, to ``thickness_mm``."""

    removed_faces: List[SwFaceDescriptor] = field(default_factory=list)
    thickness_mm: float = 0.0


@dataclass
class SwDraft(SwFeature):
    """A draft tapering the given faces by ``angle_degrees`` about a pull direction."""

    faces: List[SwFaceDescriptor] = field(default_factory=list)
    angle_degrees: float = 0.0
    pull: List[float] = field(default_factory=lambda: [0.0, 0.0, 1.0])


@dataclass
class SwHole(SwFeature):
    """A drilled hole on a placement face (geometric descriptor).

    ``center`` is the explicit drill point in model space (mm); None means drill at the
    face centroid (the kernel projects an explicit centre onto the placement face plane).
    """

    placement_face: SwFaceDescriptor = field(default_factory=SwFaceDescriptor)
    diameter_mm: float = 0.0
    depth_mm: float = 0.0
    through_all: bool = False
    center: Optional[List[float]] = None
