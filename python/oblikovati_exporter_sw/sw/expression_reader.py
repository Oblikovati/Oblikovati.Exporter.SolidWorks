# SPDX-License-Identifier: GPL-2.0-only
"""Reads a part's user parameters from its SolidWorks global-variable equations.

SolidWorks keeps equations in the IEquationMgr: global variables (``"width" = 40mm``) and
dimension-driving equations (``"D1@Sketch1" = "width" * 2``). The global variables are the
user parameters; an equation whose name targets a dimension (contains ``@``) is skipped.
Variable references are written ``"name"`` in SolidWorks; the quotes are stripped so the
Oblikovati expression references parameters by bare name (``width * 2``).

UNVERIFIED — needs a real SolidWorks session.
"""
from __future__ import annotations

from typing import Optional, Tuple

from ..model.document import SwDocument, SwExpression


def extract(model, document: SwDocument) -> None:
    manager = model.GetEquationMgr()
    if manager is None:
        return
    for i in range(manager.GetCount()):
        parsed = _parse(manager.Equation(i))
        if parsed is None:
            continue
        name, formula = parsed
        if "@" in name:  # a dimension-driving equation, not a standalone parameter
            continue
        document.expressions.append(SwExpression(name=name, formula=formula, unit=""))


def _parse(equation: str) -> Optional[Tuple[str, str]]:
    if equation is None or "=" not in equation:
        return None
    left, right = equation.split("=", 1)
    name = left.strip().strip('"').strip()
    formula = right.strip().replace('"', "")  # drop the quotes SolidWorks puts round refs
    if not name or not formula:
        return None
    return name, formula
