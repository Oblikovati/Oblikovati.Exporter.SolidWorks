# SPDX-License-Identifier: GPL-2.0-only
"""Builds geometric edge/face descriptors from SolidWorks B-rep entities (ADR-0040).

A dress-up's selected edges/faces are carried as geometry (midpoint+direction / centroid)
so Oblikovati rebinds them on recompute without host lineage keys. Vertices come back from
the SolidWorks API in metres and are scaled to millimetres (the IR contract).

UNVERIFIED: needs a real SolidWorks session.
"""
from __future__ import annotations

from typing import List, Optional

from ..model import geometry_math
from ..model.dressup import SwEdgeDescriptor, SwFaceDescriptor
from .units import M_TO_MM


def edge_descriptor(edge) -> SwEdgeDescriptor:
    a = _vertex(edge.GetStartVertex())
    b = _vertex(edge.GetEndVertex())
    if a is None or b is None:  # a closed edge (e.g. a circle) has no end vertices
        return SwEdgeDescriptor()
    return SwEdgeDescriptor(
        midpoint=geometry_math.midpoint(a, b),
        direction=geometry_math.unit_direction(a, b),
    )


def face_descriptor(face) -> SwFaceDescriptor:
    points: List[List[float]] = []
    for edge in face.GetEdges() or []:
        for vertex in (edge.GetStartVertex(), edge.GetEndVertex()):
            point = _vertex(vertex)
            if point is not None:
                points.append(point)
    return SwFaceDescriptor(centroid=geometry_math.average(points), normal=[0.0, 0.0, 0.0])


def _vertex(vertex) -> Optional[List[float]]:
    if vertex is None:
        return None
    point = vertex.GetPoint()  # [x, y, z] in metres
    return [point[0] * M_TO_MM, point[1] * M_TO_MM, point[2] * M_TO_MM]
