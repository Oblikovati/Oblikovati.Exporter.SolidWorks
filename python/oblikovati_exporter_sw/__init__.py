# SPDX-License-Identifier: GPL-2.0-only
"""Oblikovati SolidWorks exporter (Python edition).

Reads the open SolidWorks part/assembly through the SolidWorks API (over COM, via
pywin32) and writes a native, fully-parametric Oblikovati document (.opd / .oad). It runs
as an ordinary external Python script attached to a running SolidWorks — no compiled,
registered, code-signed add-in is required.

The layering mirrors the NX exporter so the family stays consistent:

    sw/        SolidWorks COM adapter (imports win32com; only exercised against live SW)
    model/     host-neutral IR        (plain dataclasses, no COM references)
    translate/ translation core       (IR -> recipe; pure, fully unit-tested)
    recipe/    Oblikovati recipe dataclasses + a dependency-free YAML emitter
    entry/     orchestration + the script entry point glue

Only the ``sw`` layer touches SolidWorks; everything below it is host-neutral and tested
on any runner. The package itself has no third-party dependencies — only the SolidWorks
adapter needs pywin32, imported lazily so the rest stays importable anywhere.
"""
