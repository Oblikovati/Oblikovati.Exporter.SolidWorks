# SPDX-License-Identifier: GPL-2.0-only
"""SolidWorks COM adapter layer.

Only the modules in this package import ``win32com``/SolidWorks; everything downstream
consumes the host-neutral IR. These modules are never imported by the test suite or on CI
(no SolidWorks/pywin32 there) — importing them requires a Windows machine with SolidWorks.
The package ``__init__`` imports nothing, so ``import oblikovati_exporter_sw`` stays
COM-free.
"""
