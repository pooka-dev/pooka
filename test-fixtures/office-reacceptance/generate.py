"""Build deterministic synthetic Office inputs and the 002 acceptance manifest."""

import hashlib
import io
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZipInfo

from lxml import etree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))
from tests.fixtures.documents.office_samples import (
    _FIXTURES,
    _PHONE,
    _SEQUENCE_UID,
    _docx,
    modern_office_sample,
)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
X = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
CORE = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
DC = "http://purl.org/dc/elements/1.1/"
OPF = "http://www.idpf.org/2007/opf/"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
WORD = "word/document.xml"
SHEET = "xl/worksheets/sheet1.xml"
SECTION = "Contents/section0.xml"
PREVIEW = "Preview/PrvText.txt"
PACKAGE = "Contents/content.hpf"
AUTHOR = "docProps/core.xml"
CUSTOM = "docProps/custom.xml"

NAME = "김\uffa0민수"
PHONE = "010-00\u200b00-9217"
RRN = "900101-12\u206034567"
EMAIL = "office\u034f-synthetic@example.test"
ADDRESS = "서울특별시 종로구 세종대로 9999"
SETTING = "settings.xml"
HANCOM_HEADER = "Contents/header.xml"
APP = "docProps/app.xml"
IMMUTABLE = "안전하게 바꿀 수 없는 위치에 가릴 값이 있습니다."
UNSUPPORTED = "지원하지 않거나 검사할 수 없는 파일 구성이 있습니다."


def files(data):
    with ZipFile(io.BytesIO(data)) as archive:
        return {
            part.filename: archive.read(part)
            for part in archive.infolist()
            if not part.is_dir()
        }


def package(parts):
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        for name, data in sorted(
            parts.items(), key=lambda item: (item[0] != "mimetype", item[0])
        ):
            archive.writestr(ZipInfo(name), data)
    return output.getvalue()


def insert(parts, path, closing, content):
    closing = closing.encode()
    assert parts[path].count(closing) == 1, (path, closing)
    parts[path] = parts[path].replace(closing, content.encode() + closing)


def relation(id_, kind, target, namespace=OFFICE + "relationships/"):
    return f'<Relationship Id="{id_}" Type="{namespace}{kind}" Target="{target}"/>'


def relations(*items):
    return f'<Relationships xmlns="{RELS}">{"".join(items)}</Relationships>'.encode()


def override(parts, path, content_type):
    insert(
        parts,
        "[Content_Types].xml",
        "</Types>",
        f'<Override PartName="/{path}" ContentType="application/vnd.openxmlformats-officedocument.'
        f'{content_type}+xml"/>',
    )


def marker(label, text, *parts, count=1):
    normalized = text.translate(str.maketrans("", "", "\u034f\u200b\u2060\uffa0"))
    fragments = {
        NAME: ["민수"],
        PHONE: ["010-0000", "9217"],
        RRN: ["900101", "34567"],
        ADDRESS: ["서울특별시", "세종대로", "9999"],
        "김&B민수": ["김민수", "민수"],
    }.get(
        text,
        [normalized.split("@")[0], "example.test"]
        if "@example.test" in normalized
        else [],
    )
    return {
        "label": label,
        "text": text,
        "parts": list(parts),
        "fragments": fragments,
        "occurrences": count,
        "nerOnly": text == NAME,
    }


def anchor(
    label, part, *, xpath=None, value=None, prefix=None, text=None, public=False
):
    return {
        "label": label,
        "text": text,
        "part": part,
        "xpath": xpath,
        "value": value,
        "prefix": prefix,
        "public": public,
    }


def removal(part, xpath=None, reported=None):
    """A part or node that a copy drops and its restore keeps dropped, as `removed_parts` reports it."""
    return {"part": part, "xpath": xpath, "reported": part if xpath is None else reported}


def add_core(parts, author, *, extended=False):
    fields = ""
    if extended:
        fields = (
            "<dc:title>word-title@example.test</dc:title>"
            "<dc:subject>word-subject@example.test</dc:subject>"
            "<cp:keywords>word-keywords@example.test</cp:keywords>"
            "<cp:lastModifiedBy>word-lastmod@example.test</cp:lastModifiedBy>"
        )
    parts[AUTHOR] = (
        f'<cp:coreProperties xmlns:cp="{CORE}" xmlns:dc="{DC}">'
        f"<dc:creator>{author}</dc:creator>{fields}</cp:coreProperties>"
    ).encode()


def add_custom(parts, value):
    parts[CUSTOM] = (
        f'<Properties xmlns="{OFFICE}custom-properties" xmlns:vt="{OFFICE}docPropsVTypes">'
        '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" name="Review">'
        f"<vt:lpwstr>{value}</vt:lpwstr></property></Properties>"
    ).encode()


def word_package(body="", content=None):
    parts = files(_docx(body))
    parts["[Content_Types].xml"] = (
        parts["[Content_Types].xml"]
        .replace(
            b'application/xml"',
            b'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"',
        )
        .replace(
            b"<Override",
            b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            b"<Override",
            1,
        )
    )
    parts["_rels/.rels"] = relations(relation("rId1", "officeDocument", WORD))
    parts[WORD] = parts[WORD].replace(
        b"<w:document ", f'<w:document xmlns:r="{OFFICE}relationships" '.encode(), 1
    )
    if content:
        parts.update(content)
    return parts


def word_users():
    body = (
        "<w:p><w:r><w:t>검토 안내</w:t></w:r></w:p>"
        f"<w:p><w:r><w:t>담당자 {NAME}에게 연락하세요.</w:t></w:r></w:p>"
        f"<w:p><w:r><w:t>{PHONE[:4]}</w:t></w:r><w:r><w:t>{PHONE[4:]}</w:t></w:r></w:p>"
        f"<w:p><w:r><w:t>{RRN}</w:t></w:r></w:p><w:p><w:r><w:t>{ADDRESS}</w:t></w:r></w:p>"
        '<w:p><w:bookmarkStart w:id="0" w:name="_top"/>'
        '<w:commentRangeStart w:id="0"/><w:r><w:t>1</w:t></w:r><w:commentRangeEnd w:id="0"/>'
        '<w:r><w:commentReference w:id="0"/></w:r><w:bookmarkEnd w:id="0"/></w:p>'
        f'<w:p><w:hyperlink w:anchor="_top"><w:r><w:t>{EMAIL}</w:t></w:r></w:hyperlink></w:p>'
        '<w:p><w:ins w:id="1" w:author="word-editor@example.test">'
        "<w:r><w:t>word-insert@example.test</w:t></w:r></w:ins></w:p>"
        '<w:p><w:del w:id="2" w:author="word-editor@example.test">'
        "<w:r><w:delText>word-delete@example.test</w:delText></w:r></w:del></w:p>"
        '<w:p><w:r><w:footnoteReference w:id="1"/></w:r><w:r><w:endnoteReference w:id="1"/></w:r></w:p>'
        '<w:sectPr><w:headerReference w:type="default" r:id="rId1"/>'
        '<w:footerReference w:type="default" r:id="rId3"/></w:sectPr>'
    )
    header = "word/header1.xml"
    comments = "word/comments.xml"
    footer = "word/footer1.xml"
    parts = word_package(
        body,
        {
            header: f'<w:hdr xmlns:w="{W}"><w:p><w:r><w:t>word-header@example.test</w:t></w:r></w:p></w:hdr>'.encode(),
            comments: (
                f'<w:comments xmlns:w="{W}"><w:comment w:id="0" w:author="word-reviewer@example.test">'
                "<w:p><w:r><w:t>word-comment@example.test</w:t></w:r></w:p></w:comment></w:comments>"
            ).encode(),
            "word/_rels/document.xml.rels": relations(
                relation("rId1", "header", "header1.xml"),
                relation("rId2", "comments", "comments.xml"),
                relation("rId3", "footer", "footer1.xml"),
                relation("rId4", "footnotes", "footnotes.xml"),
                relation("rId5", "endnotes", "endnotes.xml"),
            ),
            footer: f'<w:ftr xmlns:w="{W}"><w:p><w:r><w:t>word-footer@example.test</w:t></w:r></w:p></w:ftr>'.encode(),
        },
    )
    for kind in ("footnote", "endnote"):
        name = f"word/{kind}s.xml"
        parts[name] = (
            f'<w:{kind}s xmlns:w="{W}"><w:{kind} w:id="1">'
            f"<w:p><w:r><w:t>word-{kind}@example.test</w:t></w:r></w:p>"
            f"</w:{kind}></w:{kind}s>"
        ).encode()
        override(parts, name, f"wordprocessingml.{kind}s")
    add_core(parts, "word-author@example.test", extended=True)
    parts[APP] = (
        f'<Properties xmlns="{OFFICE}extended-properties">'
        "<Company>word-company@example.test</Company><Manager>word-manager@example.test</Manager></Properties>"
    ).encode()
    insert(
        parts,
        "_rels/.rels",
        "</Relationships>",
        relation("rId3", "extended-properties", APP),
    )
    override(parts, APP, "extended-properties")
    insert(
        parts,
        "_rels/.rels",
        "</Relationships>",
        relation(
            "rId2",
            "metadata/core-properties",
            AUTHOR,
            "http://schemas.openxmlformats.org/package/2006/relationships/",
        ),
    )
    insert(
        parts,
        "[Content_Types].xml",
        "</Types>",
        f'<Override PartName="/{AUTHOR}" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
    )
    override(parts, header, "wordprocessingml.header")
    override(parts, footer, "wordprocessingml.footer")
    override(parts, comments, "wordprocessingml.comments")
    markers = [
        marker("작성자", "word-author@example.test", AUTHOR),
        marker("주석 작성자", "word-reviewer@example.test", comments),
        marker("주석 본문", "word-comment@example.test", comments),
        marker("머리말", "word-header@example.test", header),
        marker("변경 이력 작성자", "word-editor@example.test", WORD, count=2),
        marker("삽입 이력", "word-insert@example.test", WORD),
        marker("삭제 이력", "word-delete@example.test", WORD),
        marker("내부 하이퍼링크 표시 이메일·U+034F", EMAIL, WORD),
        marker("바닥말", "word-footer@example.test", footer),
        marker("각주", "word-footnote@example.test", "word/footnotes.xml"),
        marker("미주", "word-endnote@example.test", "word/endnotes.xml"),
        *[
            marker(f"핵심 속성 {label}", f"word-{value}@example.test", AUTHOR)
            for label, value in (
                ("title", "title"),
                ("subject", "subject"),
                ("keywords", "keywords"),
                ("lastModifiedBy", "lastmod"),
            )
        ],
        marker("앱 속성 Company", "word-company@example.test", APP),
        marker("앱 속성 Manager", "word-manager@example.test", APP),
    ]
    return parts, user_markers(WORD, email=False) + markers


def user_markers(part, *, email=True):
    values = [
        marker("인명·U+FFA0", NAME, part),
        marker("전화·U+200B", PHONE, part),
        marker("주민번호·U+2060", RRN, part),
        marker("주소", ADDRESS, part),
    ]
    if email:
        values.append(marker("이메일·U+034F", EMAIL, part))
    return values


def sheet_users(parts):
    sheet = etree.fromstring(parts[SHEET])
    sheet_data = sheet.find(f"{{{X}}}sheetData")
    for i, value in enumerate((NAME, PHONE, RRN, ADDRESS, EMAIL), start=5):
        row = etree.SubElement(sheet_data, f"{{{X}}}row", r=str(i))
        cell = etree.SubElement(row, f"{{{X}}}c", r=f"A{i}", t="inlineStr")
        etree.SubElement(etree.SubElement(cell, f"{{{X}}}is"), f"{{{X}}}t").text = value
    head = etree.SubElement(sheet, f"{{{X}}}headerFooter")
    head.set("differentOddEven", "1")
    head.set("differentFirst", "1")
    fields = [
        ("oddHeader", "header"),
        ("oddFooter", "footer"),
        ("evenHeader", "evenhead"),
        ("evenFooter", "evenfoot"),
        ("firstHeader", "firsthead"),
        ("firstFooter", "firstfoot"),
    ]
    for element, value in fields:
        etree.SubElement(head, f"{{{X}}}{element}").text = f"excel-{value}@example.test"
    parts[SHEET] = etree.tostring(sheet)
    add_core(parts, "excel-author@example.test")
    return user_markers(SHEET) + [
        marker("작성자", "excel-author@example.test", AUTHOR),
        *[
            marker(element, f"excel-{value}@example.test", SHEET)
            for element, value in fields
        ],
    ]


def hwpx_users(parts):
    paragraphs = (
        f'<hp:p paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0"><hp:t>{escape(value)}</hp:t></hp:run></hp:p>'
        for value in (f"담당자 {NAME}에게 연락하세요.", PHONE, RRN, ADDRESS, EMAIL)
    )
    title = (
        '<hp:ctrl><hp:header id="1" applyPageType="BOTH">'
        '<hp:subList id="" textDirection="HORIZONTAL" lineWrap="BREAK" vertAlign="TOP" '
        'linkListIDRef="0" linkListNextIDRef="0" textWidth="0" textHeight="0" hasTextRef="0" hasNumRef="0">'
        '<hp:p paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0">'
        "<hp:t>hancom-header@example.test</hp:t></hp:run></hp:p></hp:subList></hp:header></hp:ctrl>"
    )
    parts[SECTION] = parts[SECTION].replace(b"<hp:t>", title.encode() + b"<hp:t>", 1)
    insert(parts, SECTION, "</hs:sec>", "".join(paragraphs))
    parts[PREVIEW] += f"\n{EMAIL}\n".encode()
    return user_markers(SECTION, email=False) + [
        marker("표 셀·미리보기", "010-0000-0000", SECTION, PREVIEW, count=2),
        marker("이메일·U+034F·미리보기", EMAIL, SECTION, PREVIEW, count=2),
        marker("머리말", "hancom-header@example.test", SECTION),
    ]


def ooxml_custom(parts, text):
    add_custom(parts, text)
    if b"docProps/custom.xml" not in parts["_rels/.rels"]:
        insert(
            parts,
            "_rels/.rels",
            "</Relationships>",
            relation("rId9", "custom-properties", CUSTOM),
        )
        override(parts, CUSTOM, "custom-properties")


def shared_strings(parts):
    text = "excel-shared@example.test"
    target = "xl/sharedStrings.xml"
    sheet = etree.fromstring(parts[SHEET])
    cell = sheet.find(f".//{{{X}}}c[@r='A4']")
    assert cell is not None
    cell.set("t", "s")
    cell[0].text = "0"
    parts[SHEET] = etree.tostring(sheet)
    parts[target] = (
        f'<x:sst xmlns:x="{X}" count="1" uniqueCount="1">'
        f"<x:si><x:r><x:t>{text[:7]}</x:t></x:r><x:r><x:t>{text[7:]}</x:t></x:r></x:si></x:sst>"
    ).encode()
    insert(
        parts,
        "xl/_rels/workbook.xml.rels",
        "</Relationships>",
        relation("rId8", "sharedStrings", "sharedStrings.xml"),
    )
    override(parts, target, "spreadsheetml.sharedStrings")
    return [marker("공유 문자열 분할 이메일", text, target)]


def samples():
    excel = files((_FIXTURES / "master.xlsx").read_bytes())
    hancom = files((_FIXTURES / "notice.hwpx").read_bytes())
    excel_anchors = [
        anchor("수식", SHEET, xpath=".//{*}c[@r='C4']/{*}f", value="B4*1.1"),
        anchor("병합", SHEET, xpath=".//{*}mergeCell[@ref='A1:C1']"),
        anchor(
            "공개 수치 12000",
            SHEET,
            xpath=".//{*}c[@r='B4']/{*}v",
            value="12000",
            public=True,
        ),
    ]
    hancom_anchors = [
        anchor("표", SECTION, xpath=".//{*}tbl"),
        anchor(
            "공개 수치 15000",
            SECTION,
            xpath=".//{*}t[.='15000']",
            value="15000",
            public=True,
        ),
        anchor("공개 미리보기 15000", PREVIEW, text="15000", public=True),
    ]
    word_anchors = [
        anchor("내부 링크", WORD, xpath=f".//{{{W}}}hyperlink[@{{{W}}}anchor='_top']"),
        anchor("삽입 이력", WORD, xpath=".//{*}ins"),
        anchor("삭제 이력", WORD, xpath=".//{*}del"),
        anchor("공개 본문", WORD, xpath=".//{*}t", value="검토 안내", public=True),
    ]
    yield "structure.xlsx", excel, "pass", [], excel_anchors
    yield (
        "structure.docx",
        word_package("<w:p><w:r><w:t>1</w:t></w:r></w:p>"),
        "pass",
        [],
        [
            anchor("공개 본문", WORD, xpath=".//{*}t", value="1"),
        ],
    )
    clean_hwpx = hancom.copy()
    for part in (SECTION, PREVIEW):
        clean_hwpx[part] = clean_hwpx[part].replace(b"010-0000-0000", b"0")
    yield "structure.hwpx", clean_hwpx, "pass", [], hancom_anchors

    sheet = excel.copy()
    sheet_markers = sheet_users(sheet)
    yield "user-fields.xlsx", sheet, "mask", sheet_markers, excel_anchors
    shared = excel.copy()
    yield "shared-strings.xlsx", shared, "mask", shared_strings(shared), excel_anchors
    controls = sheet.copy()
    controls[SHEET] = controls[SHEET].replace(
        b">excel-header@example.test<",
        b">&amp;C excel-header@example.test<",
    )
    yield (
        "header-control.xlsx",
        controls,
        "mask",
        sheet_markers,
        excel_anchors
        + [
            anchor("머리말 가운데 정렬", SHEET, xpath=".//{*}oddHeader", prefix="&C "),
        ],
    )
    split_name = excel.copy()
    insert(
        split_name,
        SHEET,
        "</x:worksheet>",
        "<x:headerFooter><x:oddHeader>김&amp;B민수</x:oddHeader></x:headerFooter>",
    )
    yield (
        "header-name-format.xlsx",
        split_name,
        "observe",
        [
            marker("서식 문자로 분절된 인명", "김&B민수", SHEET),
        ],
        excel_anchors,
    )
    word, word_markers = word_users()
    yield "user-fields.docx", word, "mask", word_markers, word_anchors
    hwp = hancom.copy()
    yield "user-fields.hwpx", hwp, "mask", hwpx_users(hwp), hancom_anchors

    for suffix, name in (
        (".xlsx", "excel-365"),
        (".docx", "word-365"),
        (".hwpx", "hancom-2016"),
    ):
        _, data, syntax = modern_office_sample(suffix)
        modern = files(data)
        if suffix == ".xlsx":
            text = "excel-body-uid@example.test"
            modern[SHEET] = modern[SHEET].replace(
                b">" + _SEQUENCE_UID + b"<", f">{text}<".encode()
            )
            markers = [
                marker("전화", _PHONE.decode(), SHEET),
                marker("일반 셀", text, SHEET),
            ]
            anchors = excel_anchors
        elif suffix == ".docx":
            text = "word-modern-editor@example.test"
            document = etree.fromstring(modern[WORD])
            revision = document.find(f".//{{{W}}}ins")
            field = revision.find(f".//{{{W}}}t")
            assert field.text == "宋体"
            assert revision.get(f"{{{W}}}author") == "Malgun Gothic"
            field.text = "1"
            revision.set(f"{{{W}}}author", text)
            modern[WORD] = etree.tostring(document)
            markers = [
                marker("분할 전화", _PHONE.decode(), WORD),
                marker("이력 작성자", text, WORD),
            ]
            anchors = [
                anchor(
                    "공개 본문",
                    WORD,
                    xpath=".//{*}ins/{*}r/{*}t",
                    value="1",
                    public=True,
                )
            ]
            modern["[Content_Types].xml"] = modern["[Content_Types].xml"].replace(
                b"<Override",
                b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override',
                1,
            )
        else:
            markers = [
                marker("표 셀·미리보기", "010-0000-0000", SECTION, PREVIEW, count=2)
            ]
            anchors = hancom_anchors
        syntax_anchors = [
            anchor("편집기 구문", part, text=value.decode())
            for part, value in syntax.items()
        ]
        yield name + suffix, modern, "mask", markers, anchors + syntax_anchors

    for suffix, source in (("xlsx", excel), ("docx", word_package())):
        parts = source.copy()
        text = f"{suffix}-custom@example.test"
        ooxml_custom(parts, text)
        yield (
            f"custom-properties-block.{suffix}",
            parts,
            "block",
            [marker("사용자 속성", text, CUSTOM)],
            [],
        )

    link = excel.copy()
    text = "excel-link@example.test"
    insert(
        link,
        SHEET,
        "</x:worksheet>",
        f'<x:hyperlinks><x:hyperlink ref="A4" location="A1" display="{text}"/></x:hyperlinks>',
    )
    yield (
        "hyperlink-display-block.xlsx",
        link,
        "block",
        [marker("링크 표시 속성", text, SHEET)],
        [],
    )
    link_control = link.copy()
    link_control[SHEET] = link_control[SHEET].replace(text.encode(), b"0")
    yield (
        "hyperlink-display-structure.xlsx",
        link_control,
        "pass",
        [],
        excel_anchors
        + [
            anchor("공개 링크 표시", SHEET, xpath=".//{*}hyperlink[@display='0']"),
        ],
    )

    numeric = excel.copy()
    text = "9001011234567"
    numeric[SHEET] = numeric[SHEET].replace(b">12000<", f">{text}<".encode())
    yield (
        "numeric-id-block.xlsx",
        numeric,
        "mask",
        [marker("숫자 셀 주민번호", text, SHEET)],
        [],
    )

    note = excel.copy()
    text = "excel-note@example.test"
    part = "xl/comments1.xml"
    note[part] = (
        f'<x:comments xmlns:x="{X}"><x:authors><x:author>1</x:author></x:authors>'
        f'<x:commentList><x:comment ref="A4" authorId="0"><x:text><x:t>{text}</x:t></x:text>'
        "</x:comment></x:commentList></x:comments>"
    ).encode()
    note["xl/worksheets/_rels/sheet1.xml.rels"] = relations(
        relation("rId1", "comments", "../comments1.xml")
    )
    override(note, part, "spreadsheetml.comments")
    yield "note-block.xlsx", note, "block", [marker("셀 메모", text, part)], []

    revision = excel.copy()
    text = "excel-revision@example.test"
    part = "xl/revisions/revisionHeaders.xml"
    revision[part] = (
        f'<headers xmlns="{X}" guid="{_SEQUENCE_UID.decode()}">'
        f'<header guid="{_SEQUENCE_UID.decode()}" dateTime="2026-01-01T00:00:00Z" '
        f'maxSheetId="1" userName="{text}"><sheetIdMap count="1"><sheetId val="1"/></sheetIdMap></header>'
        "</headers>"
    ).encode()
    insert(
        revision,
        "xl/_rels/workbook.xml.rels",
        "</Relationships>",
        relation("rId9", "revisionHeaders", "revisions/revisionHeaders.xml"),
    )
    override(revision, part, "spreadsheetml.revisionHeaders")
    yield (
        "revision-block.xlsx",
        revision,
        "block",
        [marker("변경 이력 작성자", text, part)],
        [],
    )

    for attribute, label in (("creator", "작성자"), ("Review", "사용자 속성")):
        parts = clean_hwpx.copy()
        text = f"hancom-{attribute.lower()}@example.test"
        insert(
            parts,
            PACKAGE,
            "</opf:metadata>",
            f'<opf:meta name="{attribute}" content="{text}"/>',
        )
        yield (
            f"{attribute.lower()}-block.hwpx",
            parts,
            "pass" if attribute == "creator" else "block",
            [marker(label, text, PACKAGE)],
            [],
        )
        control = parts.copy()
        control[PACKAGE] = control[PACKAGE].replace(text.encode(), "공개".encode())
        yield (
            f"{attribute.lower()}-structure.hwpx",
            control,
            "pass",
            [],
            hancom_anchors
            + [
                anchor(
                    label,
                    PACKAGE,
                    xpath=f".//{{*}}meta[@name='{attribute}'][@content='공개']",
                ),
            ],
        )

    setting = clean_hwpx.copy()
    text = "hancom-settings@example.test"
    setting[SETTING] = (
        '<ha:HWPApplicationSetting xmlns:ha="http://www.hancom.co.kr/hwpml/2011/app">'
        f'<ha:CaretPosition listIDRef="0" paraIDRef="0" pos="{text}"/>'
        "</ha:HWPApplicationSetting>"
    ).encode()
    yield (
        "settings-block.hwpx",
        setting,
        "block",
        [marker("앱 설정 속성", text, SETTING)],
        [],
    )
    font = clean_hwpx.copy()
    text = "hancom-font@example.test"
    header = etree.fromstring(font[HANCOM_HEADER])
    font_face = header.find(".//{*}font")
    assert font_face is not None
    font_face.set("face", text)
    font[HANCOM_HEADER] = etree.tostring(header)
    yield (
        "font-block.hwpx",
        font,
        "block",
        [marker("문서 헤더 글꼴", text, HANCOM_HEADER)],
        [],
    )

    controls = {
        "note": ('<hp:fieldBegin id="90" type="MEMO" name="{marker}"/>', "메모"),
        "hyperlink": (
            '<hp:fieldBegin id="90" type="HYPERLINK" name="{marker}"/>',
            "하이퍼링크 이름",
        ),
    }
    for name, (control, label) in controls.items():
        parts = hancom.copy()
        text = f"hancom-{name}@example.test"
        fragment = (
            f'<hp:p paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0"><hp:ctrl>'
            f"{control.format(marker=text)}</hp:ctrl><hp:t>{text}</hp:t>"
            '<hp:ctrl><hp:fieldEnd beginIDRef="90"/></hp:ctrl></hp:run></hp:p>'
        )
        insert(parts, SECTION, "</hs:sec>", fragment)
        yield f"{name}-block.hwpx", parts, "block", [marker(label, text, SECTION)], []

    history = hancom.copy()
    text = "hancom-history@example.test"
    part = "Histories/history1.xml"
    ns = "http://www.hancom.co.kr/hwpml/2011/history"
    history[part] = (
        f'<hhs:history xmlns:hhs="{ns}" version="1" userName="{text}"/>'.encode()
    )
    yield "history-block.hwpx", history, "block", [marker("변경 이력", text, part)], []

    for name, part, root, ns, content in (
        (
            "comments-extended",
            "word/commentsExtended.xml",
            "commentsEx",
            "http://schemas.microsoft.com/office/word/2012/wordml",
            "",
        ),
        (
            "people",
            "word/people.xml",
            "people",
            "http://schemas.microsoft.com/office/word/2012/wordml",
            '<w15:person w15:author="people@example.test"/>',
        ),
        (
            "custom-xml",
            "customXml/item1.xml",
            "record",
            "urn:sample",
            "<value>word-custom-xml@example.test</value>",
        ),
    ):
        parts = word_package()
        prefix = "w15:" if name != "custom-xml" else ""
        xmlns = "xmlns:w15" if prefix else "xmlns"
        parts[part] = (
            f'<{prefix}{root} {xmlns}="{ns}">{content}</{prefix}{root}>'.encode()
        )
        markers = (
            [marker("사람 목록", "people@example.test", part)]
            if name == "people"
            else [marker("임의 XML", "word-custom-xml@example.test", part)]
            if name == "custom-xml"
            else []
        )
        yield f"{name}-block.docx", parts, "block", markers, [anchor("선택 부품", part)]


def main():
    output = Path(sys.argv[1]) if len(sys.argv) == 2 else HERE
    output.mkdir(parents=True, exist_ok=True)
    manifest = []
    unsupported_parts = {
        "note-block.xlsx",
        "revision-block.xlsx",
        "history-block.hwpx",
        "comments-extended-block.docx",
        "people-block.docx",
        "custom-xml-block.docx",
    }
    unchecked_structure = {"settings-block.hwpx": SETTING, "font-block.hwpx": HANCOM_HEADER}
    creator = removal(PACKAGE, ".//{*}meta[@name='creator']", PACKAGE + ":creator")
    removed = {
        "user-fields.docx": [
            removal(APP, "./{*}Company", APP + "#Company"),
            removal(APP, "./{*}Manager", APP + "#Manager"),
        ],
        "creator-block.hwpx": [creator],
        "creator-structure.hwpx": [creator],
        # Masking a numeric cell clears every formula cache; Excel recalculates on load.
        "numeric-id-block.xlsx": [removal(SHEET, ".//{*}c[{*}f]/{*}v")],
    }
    for name, parts, expected, markers, anchors in samples():
        data = package(parts)
        (output / name).write_bytes(data)
        manifest.append(
            {
                "file": name,
                "sha256": hashlib.sha256(data).hexdigest(),
                "expected": expected,
                "nativeExpected": expected,
                "blockDetail": (
                    (
                        UNSUPPORTED
                        if name in unsupported_parts
                        else f"검사할 수 없는 문서 구조 속성입니다. [{unchecked_structure[name]}]"
                        if name in unchecked_structure
                        else IMMUTABLE
                    )
                    if expected == "block"
                    else None
                ),
                # The installed app removes the HWPX preview text with its Office repeat-value check.
                "removed": (
                    ([removal(PREVIEW)] if name.endswith(".hwpx") else [])
                    + removed.get(name, [])
                    if expected != "block"
                    else []
                ),
                "markers": markers,
                "anchors": anchors,
            }
        )
    (output / "manifest.json").write_text(
        json.dumps({"version": 2, "samples": manifest}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
