# SPDX-License-Identifier: GPL-2.0-only
"""Walks a SolidWorks assembly's component tree into IR occurrences.

Each IComponent2 becomes an SwOccurrence referencing the host-neutral document of its
prototype model (extracted via the supplied part extractor, deduped by model path so a
part placed N times exports once). A sub-assembly component recurses; a leaf extracts its
part. Component.Transform2 is the placement (IMathTransform, metres); its ArrayData holds
the rotation (0..8) and translation (9..11).

UNVERIFIED: needs a real SolidWorks session.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional

from ..model.document import SwDocument, SwDocumentKind, SwOccurrence
from .units import M_TO_MM

# swDocumentTypes_e
_SW_DOC_ASSEMBLY = 2


class ComponentReader:
    def __init__(self, extract_part: Callable[[object], SwDocument]) -> None:
        self._extract_part = extract_part
        self._docs: Dict[str, SwDocument] = {}  # keyed by prototype model path

    def occurrence(self, component) -> Optional[SwOccurrence]:
        model = component.GetModelDoc2()
        if model is None:  # a suppressed or lightweight component
            return None
        origin, rotation = _placement(component)
        return SwOccurrence(
            name=component.Name2,
            component=self._document_for(model),
            position=origin,
            rotation=rotation,
        )

    def _document_for(self, model) -> SwDocument:
        key = model.GetPathName() or model.GetTitle()
        existing = self._docs.get(key)
        if existing is not None:
            return existing
        doc = self._subassembly(model) if model.GetType() == _SW_DOC_ASSEMBLY else self._extract_part(model)
        self._docs[key] = doc
        return doc

    def _subassembly(self, model) -> SwDocument:
        doc = SwDocument(display_name=_leaf(model), kind=SwDocumentKind.ASSEMBLY)
        for child in model.GetComponents(True):
            occurrence = self.occurrence(child)
            if occurrence is not None:
                doc.occurrences.append(occurrence)
        return doc


def _placement(component):
    transform = component.Transform2
    if transform is None:
        return [0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    data = list(transform.ArrayData)
    rotation = [data[0], data[1], data[2], data[3], data[4], data[5], data[6], data[7], data[8]]
    origin = [data[9] * M_TO_MM, data[10] * M_TO_MM, data[11] * M_TO_MM]
    return origin, rotation


def _leaf(model) -> str:
    import os

    return os.path.splitext(model.GetTitle() or "untitled")[0]
