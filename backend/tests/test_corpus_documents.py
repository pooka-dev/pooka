"""Validate the physical documents and their gold labels without product parsers."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

BACKEND = Path(__file__).resolve().parents[1]
CORPUS = BACKEND / "evals/corpus/v1/documents"
CASES = {row["case_id"]: row for row in json.loads((CORPUS / "cases.json").read_text())}
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
SHEET = "xl/worksheets/sheet1.xml"


def table_rows(filename):
    with ZipFile(filename) as archive:
        assert archive.read("mimetype") == b"application/hwp+zip"
        section = ET.fromstring(archive.read("Contents/section0.xml"))
    (table,) = list(section.iter(HP + "tbl"))
    rows = []
    for r, row in enumerate(table.findall(HP + "tr")):
        values = []
        for c, cell in enumerate(row.findall(HP + "tc")):
            address = cell.find(HP + "cellAddr")
            assert (int(address.get("rowAddr")), int(address.get("colAddr"))) == (r, c)
            values.append("".join(t.text or "" for t in cell.iter(HP + "t")))
        assert len(values) == int(table.get("colCnt"))
        rows.append(values)
    assert len(rows) == int(table.get("rowCnt"))
    return rows


def test_extract_fixtures_contain_the_labeled_bytes_and_coordinates():
    for name in ("doc.notice_hwp", "doc.notice_hwpx", "doc.line_items"):
        case = CASES[name]
        original = (BACKEND / case["input"]["source"]["$file"]).read_bytes()
        assert hashlib.sha256(original).hexdigest() == case["expected"]["source_sha256"]
    hwp = BACKEND / CASES["doc.notice_hwp"]["input"]["source"]["$file"]
    assert hwp.read_bytes().startswith(bytes.fromhex("D0 CF 11 E0 A1 B1 1A E1"))
    hwpx = CASES["doc.notice_hwpx"]
    table = table_rows(BACKEND / hwpx["input"]["source"]["$file"])
    evidence = hwpx["expected"]["evidence"]
    assert table[evidence["row"] - 1][evidence["column"] - 1] == evidence["text"]
    assert table[0][evidence["column"] - 1] == evidence["header"]
    assert table_rows(CORPUS / "line-items.hwpx") == CASES["doc.line_items"]["expected"]["rows"]
    broken = CASES["doc.broken_section"]
    with pytest.raises(ET.ParseError):
        table_rows(BACKEND / broken["input"]["source"]["$file"])
    assert broken["expected"]["evidence"] == []


def test_grounding_cases_refer_to_the_actual_vendor_and_field():
    context = json.loads((CORPUS / "selected-context.json").read_text())
    table = table_rows(BACKEND / context["source"]["$file"])
    headers = table[0]
    target = context["target"]
    binding = context["approved_entity_binding"]
    assert (binding["owner"], binding["room"], binding["base_version"]) == (
        context["owner"],
        context["room"],
        context["base_version"],
    )
    with ZipFile(BACKEND / context["workbook"]["$file"]) as archive:
        worksheet = ET.fromstring(archive.read(SHEET))
    label = worksheet.find(f".//{X}c[@r='{binding['cell']}']/{X}v").text
    assert label == binding["approved_label"]
    assert target["entity_id"] == binding["registry_id"]
    assert any(
        row[0] == label and row[headers.index(binding["source_id_column"])] == target["entity_id"]
        for row in table[1:]
    )
    for key, evidence in context["evidence"].items():
        assert key in context["approved_evidence_refs"]
        assert (evidence["section"], evidence["table"]) == (1, 1)
        row = table[evidence["row"] - 1]
        assert row[evidence["column"] - 1] == evidence["text"]
        assert headers[evidence["column"] - 1] == evidence["header"]
        assert row[headers.index("거래처코드")] == evidence["entity_id"]
    for label in (
        "right_quote",
        "wrong_vendor",
        "wrong_field",
        "equal_quote_wrong_vendor",
    ):
        case = CASES[f"doc.{label}"]
        (change,) = case["input"]["model_response"]["changes"]
        evidence = context["evidence"][change["evidence_refs"][0]]
        assert change["target_ref"] == target["target_ref"]
        assert change["value"] == int(evidence["text"])
    right = CASES["doc.right_quote"]["input"]["model_response"]["changes"][0]
    wrong = CASES["doc.equal_quote_wrong_vendor"]["input"]["model_response"]["changes"][0]
    assert right["value"] == wrong["value"] and right["evidence_refs"] != wrong["evidence_refs"]

    foreign = CASES["doc.foreign_evidence"]
    issued = foreign["upstream_fixture"]["other_issued_refs"]
    (foreign_ref,) = foreign["input"]["model_response"]["changes"][0]["evidence_refs"]
    assert issued["source"] == context["source"] and issued["room"] == context["room"]
    assert issued["run"] != context["run"] and foreign_ref not in context["approved_evidence_refs"]
    assert issued["evidence"][foreign_ref] == context["evidence"][right["evidence_refs"][0]]
