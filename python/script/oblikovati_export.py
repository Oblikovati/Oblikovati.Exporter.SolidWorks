# SPDX-License-Identifier: GPL-2.0-only
"""Export the open SolidWorks document to a native Oblikovati .opd/.oad.

Run this as an ordinary external Python script (``python oblikovati_export.py``) on a
machine where SolidWorks is open and ``pywin32`` is installed. It attaches to the running
SolidWorks over COM, reads the active document, and writes the Oblikovati document(s) next
to the source part — no compiled, registered, code-signed add-in is involved.

The exporter package is shipped beside this script, so its folder is put on sys.path first.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from oblikovati_exporter_sw.entry import export_job  # noqa: E402
from oblikovati_exporter_sw.entry.document_sink import DirectoryDocumentSink  # noqa: E402
from oblikovati_exporter_sw.sw.session_adapter import SwSessionAdapter  # noqa: E402


def main() -> None:
    adapter = SwSessionAdapter()
    sink = DirectoryDocumentSink(adapter.output_directory())
    summary = export_job.run(adapter, sink)
    adapter.show_message(summary)
    print(summary)


if __name__ == "__main__":
    main()
