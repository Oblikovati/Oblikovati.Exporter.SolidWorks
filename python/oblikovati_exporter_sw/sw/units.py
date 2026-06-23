# SPDX-License-Identifier: GPL-2.0-only
"""Unit conversions for the SolidWorks adapter.

The SolidWorks API works in SI base units — lengths in METRES, angles in RADIANS — while
the host-neutral IR is in millimetres and degrees (the translator then converts mm->cm and
deg->rad for the recipe). So the adapter scales every length by 1000 and every angle by
180/pi as it reads.
"""
from __future__ import annotations

import math
from typing import List

M_TO_MM = 1000.0
RAD_TO_DEG = 180.0 / math.pi


def point_mm(point) -> List[float]:
    """A SolidWorks point object (X/Y/Z in metres) as a 3D point in millimetres."""
    return [point.X * M_TO_MM, point.Y * M_TO_MM, point.Z * M_TO_MM]


def xyz_mm(x: float, y: float, z: float) -> List[float]:
    return [x * M_TO_MM, y * M_TO_MM, z * M_TO_MM]
