# SPDX-License-Identifier: GPL-2.0-only
"""The thin seam over a live SolidWorks session (COM-free so tests can fake it).

The orchestrator depends on this Protocol, not on SolidWorks, so it can be driven by a
fake in tests. The production implementation is ``SwSessionAdapter`` in session_adapter.py.
"""
from __future__ import annotations

from typing import Protocol

from ..model.document import SwDocument


class SwSession(Protocol):
    """Reads the current active part/assembly into the host-neutral IR.

    The ``report`` (an ExportReport) collects extraction diagnostics so anything the
    reader cannot map is surfaced to the user rather than silently dropped.
    """

    def extract_work_document(self, report) -> SwDocument: ...
