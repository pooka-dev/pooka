"""Synthetic Office syntax shared by the regression and desktop acceptance suites."""

import io
from pathlib import Path
from zipfile import ZipFile

import lxml.etree as etree

_PHONE = b"010-0000-9876"
_FIXTURES = Path(__file__).parent
_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_XR = "http://schemas.microsoft.com/office/spreadsheetml/2014/revision"
_SEQUENCE_UID = b"{00000000-0001-0000-0000-000000000000}"


def _docx(
    body: str = "<w:p><w:r><w:t>전화 010-</w:t></w:r><w:r><w:t>0000-9876 확인</w:t></w:r></w:p>",
) -> bytes:
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" ContentType="application/xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="word/document.xml" Id="r1" Type="officeDocument"/></Relationships>',
        )
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>",
        )
    return output.getvalue()


def _with_office_parts(data: bytes, parts: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as source, ZipFile(output, "w") as target:
        for name in source.namelist():
            if name not in parts:
                target.writestr(name, source.read(name))
        for name, value in parts.items():
            target.writestr(name, value)
    return output.getvalue()


def _office_sample_root(
    data: bytes, namespaces: dict[str, str], *, ignorable: bool = True
) -> etree._Element:
    source = etree.fromstring(data)
    nsmap = source.nsmap | namespaces
    if ignorable:
        nsmap["mc"] = _MC
    root = etree.Element(source.tag, attrib=source.attrib, nsmap=nsmap)
    root.text = source.text
    root.extend(source)
    if ignorable:
        root.set(f"{{{_MC}}}Ignorable", " ".join(namespaces))
    return root


def _office_theme(book: ZipFile) -> bytes:
    root = etree.fromstring(book.read("xl/theme/theme1.xml"))
    namespace = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    for collection in root.iter(namespace + "minorFont", namespace + "majorFont"):
        for script, font in (
            ("Hans", "宋体"),
            ("Hang", "Malgun Gothic"),
            ("Hebr", "Arial Unicode MS"),
        ):
            etree.SubElement(collection, namespace + "font", script=script, typeface=font)
    return etree.tostring(root)


def modern_office_sample(suffix: str) -> tuple[str, bytes, dict[str, bytes]]:
    workbook = (_FIXTURES / "master.xlsx").read_bytes()
    if suffix == ".xlsx":
        part = "xl/worksheets/sheet1.xml"
        with ZipFile(io.BytesIO(workbook)) as source:
            sheet = _office_sample_root(
                source.read(part),
                {
                    "x14ac": "http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac",
                    "xr": _XR,
                    "xr2": "http://schemas.microsoft.com/office/spreadsheetml/2015/revision2",
                    "xr3": "http://schemas.microsoft.com/office/spreadsheetml/2016/revision3",
                },
            )
            sheet.set(f"{{{_XR}}}uid", _SEQUENCE_UID.decode())
            ns = "{" + sheet.nsmap["x"] + "}"
            row = sheet.find(f".//{ns}row[@r='4']")
            assert row is not None
            row.set(f"{{{sheet.nsmap['x14ac']}}}dyDescent", "0.25")
            cell = row.find(f"{ns}c[@r='A4']/{ns}v")
            assert cell is not None
            cell.text = _PHONE.decode()
            other = etree.SubElement(row, ns + "c", r="D4", t="str")
            etree.SubElement(other, ns + "v").text = _SEQUENCE_UID.decode()
            sheet_xml = etree.tostring(sheet)
            theme = _office_theme(source)
        data = _with_office_parts(workbook, {part: sheet_xml, "xl/theme/theme1.xml": theme})
        return (
            suffix,
            data,
            {
                part: b'xr:uid="' + _SEQUENCE_UID + b'"',
                "xl/theme/theme1.xml": b'typeface="Malgun Gothic"',
            },
        )
    if suffix == ".docx":
        part = "word/document.xml"
        data = _docx()
        with ZipFile(io.BytesIO(data)) as source, ZipFile(io.BytesIO(workbook)) as book:
            document = _office_sample_root(
                source.read(part),
                {
                    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
                    "w15": "http://schemas.microsoft.com/office/word/2012/wordml",
                    "w16se": "http://schemas.microsoft.com/office/word/2015/wordml/symex",
                    "w16cid": "http://schemas.microsoft.com/office/word/2016/wordml/cid",
                    "w16": "http://schemas.microsoft.com/office/word/2018/wordml",
                    "w16cex": "http://schemas.microsoft.com/office/word/2018/wordml/cex",
                    "w16sdtdh": "http://schemas.microsoft.com/office/word/2020/wordml/sdtdatahash",
                },
            )
            word = "{" + document.nsmap["w"] + "}"
            body = document.find(word + "body")
            assert body is not None
            paragraph = etree.SubElement(body, word + "p")
            revision = etree.SubElement(
                paragraph, word + "ins", {word + "id": "0", word + "author": "Malgun Gothic"}
            )
            etree.SubElement(etree.SubElement(revision, word + "r"), word + "t").text = "宋体"
            types = source.read("[Content_Types].xml").replace(
                b'application/xml"',
                b'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"',
            )
            types = types.replace(
                b"</Types>",
                b'<Override PartName="/word/theme/theme1.xml" '
                b'ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/></Types>',
            )
            root_rels = source.read("_rels/.rels").replace(
                b'Type="officeDocument"',
                b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"',
            )
            theme = _office_theme(book)
        data = _with_office_parts(
            data,
            {
                part: etree.tostring(document),
                "[Content_Types].xml": types,
                "_rels/.rels": root_rels,
                "word/theme/theme1.xml": theme,
                "word/_rels/document.xml.rels": (
                    b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    b'<Relationship Id="rId1" '
                    b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" '
                    b'Target="theme/theme1.xml"/></Relationships>'
                ),
            },
        )
        return (
            suffix,
            data,
            {part: b"w16cid=", "word/theme/theme1.xml": b'typeface="Arial Unicode MS"'},
        )
    part = "Contents/header.xml"
    data = (_FIXTURES / "notice.hwpx").read_bytes()
    with ZipFile(io.BytesIO(data)) as source:
        head = _office_sample_root(
            source.read(part),
            {
                "hp10": "http://www.hancom.co.kr/hwpml/2016/paragraph",
                "hhs": "http://www.hancom.co.kr/hwpml/2011/history",
                "hm": "http://www.hancom.co.kr/hwpml/2011/master-page",
                "ooxmlchart": "http://www.hancom.co.kr/hwpml/2016/ooxmlchart",
                "hwpunitchar": "http://www.hancom.co.kr/hwpml/2016/HwpUnitChar",
                "epub": "http://www.idpf.org/2007/ops",
                "config": "urn:oasis:names:tc:opendocument:xmlns:config:1.0",
            },
            ignorable=False,
        )
    for font in head.iter(f"{{{head.nsmap['hh']}}}font"):
        font.set("face", "함초롬바탕" if font.get("id") == "0" else "함초롬돋움")
    return (
        suffix,
        _with_office_parts(data, {part: etree.tostring(head)}),
        {
            part: 'face="함초롬바탕"'.encode(),
        },
    )
