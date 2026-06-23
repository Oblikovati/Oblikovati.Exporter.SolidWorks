# SPDX-License-Identifier: GPL-2.0-only
"""The SolidWorks-neutral root document and expression IR.

The SolidWorks adapter populates this from a live session; the translator consumes only
this (never SolidWorks). All lengths in the IR are millimetres (the adapter normalises SolidWorks's
part units); the translator converts to the recipe's centimetre database unit.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import List

from .feature import SwFeature
from .sketch import SwSketch
from .workfeature import SwWorkPlane


class SwDocumentKind(enum.IntEnum):
    """Kind of an extracted SolidWorks document (mirrors Oblikovati's document types)."""

    PART = 1
    ASSEMBLY = 2


@dataclass
class SwExpression:
    """One SolidWorks expression (the SolidWorks equivalent of an Oblikovati parameter).

    ``formula`` is the raw SolidWorks right-hand side and may reference other expressions by
    name (e.g. ``"width * 2"``). ``unit`` is the abbreviation SolidWorks associates with it.
    """

    name: str = ""
    formula: str = ""
    unit: str = ""


@dataclass
class SwOccurrence:
    """One placed component in an assembly.

    The referenced ``component`` document is shared by reference so instances dedup to
    one exported file. ``position`` is the translation (mm); ``rotation`` is a row-major
    3x3 (identity by default).
    """

    name: str = ""
    component: "SwDocument" = None  # type: ignore[assignment]
    position: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    rotation: List[float] = field(default_factory=lambda: [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0])


@dataclass
class SwDocument:
    """The SolidWorks-neutral root of one extracted document."""

    display_name: str = ""
    kind: SwDocumentKind = SwDocumentKind.PART
    length_unit: str = "mm"
    angle_unit: str = "deg"
    expressions: List[SwExpression] = field(default_factory=list)
    work_planes: List[SwWorkPlane] = field(default_factory=list)
    sketches: List[SwSketch] = field(default_factory=list)
    features: List[SwFeature] = field(default_factory=list)
    occurrences: List[SwOccurrence] = field(default_factory=list)
