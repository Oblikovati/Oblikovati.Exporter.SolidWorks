# SPDX-License-Identifier: GPL-2.0-only
"""Production SwSession backed by the live SolidWorks COM session (pywin32).

This is the single class allowed to read SolidWorks types; everything downstream consumes
the host-neutral SwDocument. It attaches to a running SolidWorks (or starts one), reads the
active document, and dispatches a part vs an assembly. Reading is non-destructive — it only
queries feature definitions, never edits or rebuilds.

UNVERIFIED: needs a real SolidWorks session; the SolidWorks API member shapes follow the
documented COM API (help.solidworks.com) and must be confirmed live.
"""
from __future__ import annotations

import os
import tempfile

from ..model.document import SwDocument, SwDocumentKind
from . import component_reader, expression_reader, feature_reader, sketch_reader

# swDocumentTypes_e
_SW_DOC_PART = 1
_SW_DOC_ASSEMBLY = 2
# swUserPreferenceIntegerValue_e.swUnitsLinear and swLengthUnit_e values.
_SW_UNITS_LINEAR = 49
_LENGTH_UNITS = {0: "mm", 1: "cm", 2: "m", 3: "in", 4: "ft"}


class SwSessionAdapter:
    def __init__(self, app=None) -> None:
        self._app = app if app is not None else _connect()

    def extract_work_document(self, report) -> SwDocument:
        model = self._app.ActiveDoc
        if model is None:
            raise RuntimeError("no active document is open in SolidWorks")
        if model.GetType() == _SW_DOC_ASSEMBLY:
            return self._extract_assembly(model, report)
        return self._extract_part(model, report)

    def _extract_part(self, model, report) -> SwDocument:
        document = SwDocument(
            display_name=_leaf(model),
            kind=SwDocumentKind.PART,
            length_unit=_length_unit_of(model),
            angle_unit="deg",
        )
        expression_reader.extract(model, document)
        # Maps a sketch feature's name to its IR sketch index so a sketch-based feature can
        # resolve its profile sketch (SolidWorks features name their parent sketch).
        sketch_index_by_name = {}
        sketch_reader.extract(model, document, sketch_index_by_name, report)
        feature_reader.extract(model, document, sketch_index_by_name, report)
        return document

    def _extract_assembly(self, model, report) -> SwDocument:
        document = SwDocument(
            display_name=_leaf(model),
            kind=SwDocumentKind.ASSEMBLY,
            length_unit=_length_unit_of(model),
        )
        components = component_reader.ComponentReader(
            lambda child_model: self._extract_part(child_model, report)
        )
        for component in model.GetComponents(True):  # top-level only
            occurrence = components.occurrence(component)
            if occurrence is not None:
                document.occurrences.append(occurrence)
        return document

    def output_directory(self) -> str:
        """Where to write exported documents: the active doc's folder, or temp if unsaved."""
        model = self._app.ActiveDoc
        path = model.GetPathName() if model is not None else ""
        directory = os.path.dirname(path) if path else ""
        return directory if directory else tempfile.gettempdir()

    def show_message(self, text: str) -> None:
        """Shows the export summary to the user (falls back to stdout)."""
        try:
            self._app.SendMsgToUser2(text, 0, 0)
        except Exception:  # pragma: no cover - live-only path
            print(text)


def _connect():
    import win32com.client

    try:  # attach to the SolidWorks the user already has open
        return win32com.client.GetActiveObject("SldWorks.Application")
    except Exception:
        return win32com.client.Dispatch("SldWorks.Application")


def _leaf(model) -> str:
    title = model.GetTitle() or "untitled"
    return os.path.splitext(title)[0]


def _length_unit_of(model) -> str:
    try:
        value = model.GetUserPreferenceIntegerValue(_units_linear_pref())
    except Exception:  # pragma: no cover - live-only path
        return "mm"
    return _LENGTH_UNITS.get(value, "mm")


def _units_linear_pref() -> int:
    # swUserPreferenceIntegerValue_e.swUnitsLinear; resolve from the live constants, else
    # the documented value.
    try:
        from win32com.client import constants

        value = getattr(constants, "swUnitsLinear", None)
        if isinstance(value, int):
            return value
    except Exception:  # pragma: no cover - live-only path
        pass
    return _SW_UNITS_LINEAR
