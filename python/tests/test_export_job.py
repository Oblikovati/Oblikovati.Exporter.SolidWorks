# SPDX-License-Identifier: GPL-2.0-only
"""End-to-end orchestration test driven by a fake SolidWorks session and a fake sink."""
from oblikovati_exporter_sw.entry import export_job, report_formatter
from oblikovati_exporter_sw.entry.export_runner import ExportRunner
from oblikovati_exporter_sw.fixtures import sample_parts
from oblikovati_exporter_sw.recipe.yaml_writer import RecipeYamlWriter
from oblikovati_exporter_sw.translate.document_translator import DocumentTranslator


class FakeSwSession:
    """A fake SwSession that yields a prepared SolidWorks-neutral document (no SolidWorks)."""

    def __init__(self, document):
        self._document = document

    def extract_work_document(self, report):
        return self._document


class FakeDocumentSink:
    """Collects written files in memory instead of touching the filesystem."""

    def __init__(self):
        self.written = {}

    def write(self, file_name, yaml_text):
        self.written[file_name] = yaml_text


def test_export_job_writes_part_and_returns_summary():
    sink = FakeDocumentSink()
    summary = export_job.run(FakeSwSession(sample_parts.box_part()), sink)
    assert "box-part.opd" in sink.written
    assert sink.written["box-part.opd"].startswith("schemaVersion: 2\n")
    assert "Exported 1 document(s)" in summary
    assert "No warnings" in summary


def test_export_job_writes_assembly_and_components():
    sink = FakeDocumentSink()
    export_job.run(FakeSwSession(sample_parts.assembly_doc()), sink)
    assert set(sink.written) == {"assembly.oad", "box-component.opd"}


def test_runner_collects_warnings_in_report():
    from oblikovati_exporter_sw.model.document import SwDocument, SwDocumentKind
    from oblikovati_exporter_sw.model.feature import SwFeature

    doc = SwDocument(display_name="p", kind=SwDocumentKind.PART)
    doc.features.append(SwFeature(name="weird"))  # base feature => unsupported
    output = ExportRunner(FakeSwSession(doc), DocumentTranslator(), RecipeYamlWriter()).run()
    assert output.report.has_warnings
    summary = report_formatter.summarize(output)
    assert "need attention" in summary
