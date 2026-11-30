"""Synthetic P3-a q1–q7 and r1–r2 review cases, run against local product code."""

import io
import random
import re
from pathlib import Path
from zipfile import ZipFile

from app.schemas.file_pseudonyms import FileProtectionInput
from app.services.pii.file_pseudonyms import _operate
from pipeline.file_pseudonyms import FileProtectionError, Vault, restore
from pipeline.file_pseudonyms.excel_numbers import identifier_views

SH = "xl/worksheets/sheet1.xml"
WB = "xl/workbook.xml"
BASE, _ = restore(
    (Path("tests/fixtures/documents") / "master.xlsx").read_bytes(),
    ".xlsx",
    vault=Vault(),
)


def parts_text(data):
    with ZipFile(io.BytesIO(data)) as archive:
        return {
            name: archive.read(name).decode("utf-8", "replace")
            for name in archive.namelist()
        }


def edit(parts):
    output = io.BytesIO()
    with ZipFile(io.BytesIO(BASE)) as source, ZipFile(output, "w") as target:
        for name in source.namelist():
            text = source.read(name).decode()
            for part, before, after in parts:
                if part != name:
                    continue
                if before not in text:
                    before = before.replace(" />", "/>")
                if before not in text:
                    raise AssertionError(f"Missing fixture text for {name}.")
                text = text.replace(before, after, 1)
            target.writestr(name, text.encode())
        for part, before, text in parts:
            if part.startswith("ADD:") and before is None:
                target.writestr(part.removeprefix("ADD:"), text)
    return output.getvalue()


def op(operation, data, vault):
    return _operate(
        FileProtectionInput(operation=operation, format="xlsx", data=""),
        data,
        vault,
        {},
    )


def run(label, edits, needles=()):
    expected = EXPECTED_EXCEPTIONS.get(label, "protected")
    source = edit(edits)
    vault = Vault()
    try:
        copy, report = op("mask", source, vault)
    except FileProtectionError as error:
        if expected != "block" or vault.entries or vault.excel_paths:
            raise AssertionError(
                f"{label}: unexpected rejection or populated vault."
            ) from error
        print(f"[{label}] BLOCK {error}")
        return None
    if expected == "block":
        raise AssertionError(f"{label}: expected rejection.")
    op("verify", copy, vault)
    restored, recovery = op("restore", copy, vault)
    assert recovery.unresolved == 0, label
    views = parts_text(copy)
    hits = [
        needle for needle in needles if any(needle in text for text in views.values())
    ]
    assert bool(hits) == (expected == "public"), (label, hits)
    exact = parts_text(restored) == parts_text(source)
    print(
        f"[{label}] ISSUED changed={report.changed} residual={hits or 0} verify=ok restore_exact={exact}"
    )
    return copy


B = parts_text(BASE)
SD = re.search(r"<x:sheetData>.*</x:sheetData>", B[SH], re.DOTALL)[0]
MC = re.search(r"<x:mergeCells.*?</x:mergeCells>", B[SH], re.DOTALL)[0]


def c(ref, v, kind="n", f=None):
    if kind == "str" and f is None:
        return f'<x:c r="{ref}" t="str"><x:v>{v}</x:v></x:c>'
    if kind == "inl":
        return f'<x:c r="{ref}" t="inlineStr"><x:is><x:t>{v}</x:t></x:is></x:c>'
    fx = f"<x:f>{f}</x:f>" if f else ""
    t = ' t="str"' if kind == "str" else ""
    return f'<x:c r="{ref}"{t}>{fx}<x:v>{v}</x:v></x:c>'


def sheet(rows, merge=None):
    body = "".join(
        f'<x:row r="{r}">' + "".join(cells) + "</x:row>" for r, cells in rows
    )
    edits = [(SH, SD, f"<x:sheetData>{body}</x:sheetData>")]
    edits.append((SH, MC, merge or ""))
    return edits


def go(label, rows, needles, merge=None, extra=()):
    copy = run(label, sheet(rows, merge) + list(extra), needles=needles)
    if copy:
        t = parts_text(copy)
        formulas = re.findall(r"<x:f>[^<]*</x:f>", t[SH])
        calc = re.search(r"<x:calcPr[^>]*>", t[WB])
        if formulas:
            print(
                "    formulas:",
                formulas[:3],
                "calc:",
                calc[0] if calc else None,
                "v-left:",
                len(re.findall(r"<x:v>", t[SH])),
            )


def q1():
    # A. unlabeled numeric identifiers
    for v, what in [
        ("9001011234567", "RRN13"),
        ("912253123456", "RRN2009 lost0"),
        ("101014123456", "RRN2010 lost0"),
        ("612014123456", "RRN2006 lost0"),
        ("1013123456", "RRN2000 lost00"),
        ("4111111111111111", "card luhn"),
        ("4111111111111112", "card nonluhn"),
        ("1208147521", "biz no"),
        ("111234567890", "driver lic"),
        ("110123456789", "acct12"),
        ("1002123456789", "acct13"),
        ("12345678", "emp8"),
        ("20231234", "emp8b"),
        ("1012345678", "phone"),
        ("21234567", "seoul8"),
        ("212345678", "seoul9"),
        ("1588123", "x"),
    ]:
        go(f"A {what} {v}", [(4, [c("B4", v)])], (v,))


def q2():
    # lost-zero RRN for 2001-2009 births, real shape YYMMDD-[34]XXXXXX
    for rrn in [
        "0105153123456",
        "0901014123456",
        "0503154123456",
        "0712254234567",
        "0308313456789",
        "0002294123456",
    ]:
        v = str(int(rrn))
        go(f"RRN {rrn} as number {v}", [(4, [c("B4", v)])], (v,))
        go(
            f"RRN {rrn} with label 주민번호",
            [(3, [c("B3", "주민등록번호", "str")]), (4, [c("B4", v)])],
            (v,),
        )
    # text forms rules sanity
    for t in [
        "11-12-345678-90",
        "111234567890",
        "운전면허 11-12-345678-90",
        "120-81-47521",
        "0105153123456",
        "010515-3123456",
    ]:
        go(f"text {t}", [(4, [c("B4", t, "str")])], (t,))


def q3():
    A = "110123456789"
    go("L0 no label", [(4, [c("B4", A)])], (A,))
    go("L1 left same row", [(4, [c("A4", "계좌번호", "str"), c("B4", A)])], (A,))
    go(
        "L2 header row1 col B, data row 40",
        [(1, [c("B1", "계좌번호", "str")])]
        + [(r, [c(f"A{r}", "x", "str")]) for r in range(2, 39)]
        + [(40, [c("B40", A)])],
        (A,),
    )
    go(
        "L3 header 2 rows above",
        [
            (2, [c("B2", "계좌번호", "str")]),
            (3, [c("B3", "", "str")]),
            (4, [c("B4", A)]),
        ],
        (A,),
    )
    go(
        "L4 header row 10, data 45 rows below",
        [(r, [c(f"A{r}", "x", "str")]) for r in range(1, 10)]
        + [(10, [c("B10", "계좌번호", "str")])]
        + [(r, [c(f"A{r}", "x", "str")]) for r in range(11, 55)]
        + [(55, [c("B55", A)])],
        (A,),
    )
    go(
        "L5 merged header A1:C1 over col B",
        [(1, [c("A1", "입금 계좌", "str")]), (2, [c("B2", A)])],
        (A,),
        merge='<x:mergeCells count="1"><x:mergeCell ref="A1:C1"/></x:mergeCells>',
    )
    go(
        "L6 label 통장번호",
        [(1, [c("B1", "통장번호", "str")]), (2, [c("B2", A)])],
        (A,),
    )
    go("L7 label A/C No", [(1, [c("B1", "A/C No", "str")]), (2, [c("B2", A)])], (A,))
    go("L8 label right of value", [(4, [c("A4", A), c("B4", "계좌", "str")])], (A,))
    go(
        "L9 label 4 cols left",
        [
            (
                4,
                [
                    c("A4", "계좌", "str"),
                    c("B4", "x", "str"),
                    c("C4", "y", "str"),
                    c("D4", "z", "str"),
                    c("E4", A),
                ],
            )
        ],
        (A,),
    )
    go(
        "L10 inlineStr label",
        [(1, [c("B1", "계좌번호", "inl")]), (2, [c("B2", A)])],
        (A,),
    )
    go(
        "L11 label 'Bank' english",
        [(1, [c("B1", "Bank No", "str")]), (2, [c("B2", A)])],
        (A,),
    )
    go(
        "L12 label formula string",
        [(1, [c("B1", "계좌번호", "str", f='"계좌번호"')]), (2, [c("B2", A)])],
        (A,),
    )
    go(
        "L13 header two-row (row1 '예금주/계좌' merged, row2 '번호')",
        [
            (1, [c("A1", "예금 정보 (계좌)", "str")]),
            (2, [c("A2", "이름", "str"), c("B2", "번호", "str")]),
            (3, [c("B3", A)]),
        ],
        (A,),
        merge='<x:mergeCells count="1"><x:mergeCell ref="A1:B1"/></x:mergeCells>',
    )


def q4():
    WBC = '<x:calcPr fullCalcOnLoad="1"/>'
    nocalc = [(WB, WBC, "")]
    go(
        "F1 phone parts concat",
        [
            (
                4,
                [
                    c("A4", "010", "str"),
                    c("B4", "1234"),
                    c("C4", "5678"),
                    c(
                        "D4",
                        "010-1234-5678",
                        "str",
                        f='A4&amp;"-"&amp;B4&amp;"-"&amp;C4',
                    ),
                ],
            )
        ],
        ("010-1234-5678",),
        extra=nocalc,
    )
    go(
        "F2 name parts concat",
        [
            (
                4,
                [
                    c("A4", "김", "str"),
                    c("B4", "민수", "str"),
                    c("D4", "김민수", "str", f="A4&amp;B4"),
                ],
            )
        ],
        ("김민수",),
        extra=nocalc,
    )
    go(
        "F3 literal+number RRN",
        [(4, [c("D4", "900101-1234567", "str", f='"900101-"&amp;1234567')])],
        ("900101-1234567",),
        extra=nocalc,
    )
    go(
        "F4 RRN parts cells",
        [
            (
                4,
                [
                    c("A4", "900101"),
                    c("B4", "1234567"),
                    c("D4", "900101-1234567", "str", f='A4&amp;"-"&amp;B4'),
                ],
            )
        ],
        ("900101-1234567",),
        extra=nocalc,
    )
    go(
        "F5 TEXT phone of small",
        [
            (
                4,
                [
                    c("A4", "12345678"),
                    c(
                        "D4",
                        "010-1234-5678",
                        "str",
                        f='"010-"&amp;TEXT(A4,"0000-0000")',
                    ),
                ],
            )
        ],
        ("010-1234-5678",),
        extra=nocalc,
    )
    go(
        "F6 arithmetic phone",
        [(4, [c("A4", "12345678"), c("D4", "1012345678", f="A4+1000000000")])],
        ("1012345678",),
        extra=nocalc,
    )
    go(
        "F7 email concat",
        [
            (
                4,
                [
                    c("A4", "minsu.kim", "str"),
                    c("B4", "example.com", "str"),
                    c("D4", "minsu.kim@example.com", "str", f='A4&amp;"@"&amp;B4'),
                ],
            )
        ],
        ("minsu.kim@example.com",),
        extra=nocalc,
    )
    go(
        "F8 quoted escape literal",
        [(4, [c("D4", 'a"010-1234-5678', "str", f='"a""010-1234-5678"')])],
        ("010-1234-5678",),
        extra=nocalc,
    )
    go(
        "F9 literal split",
        [(4, [c("D4", "010-1234-5678", "str", f='"010-12"&amp;"34-5678"')])],
        ("010-1234-5678",),
        extra=nocalc,
    )
    go("F10 CHAR", [(4, [c("D4", "0", "str", f="CHAR(48)")])], (), extra=nocalc)
    go(
        "F11 SUBSTITUTE obf",
        [
            (
                4,
                [
                    c(
                        "D4",
                        "010-1234-5678",
                        "str",
                        f='SUBSTITUTE("O1O-1234-5678","O","0")',
                    )
                ],
            )
        ],
        ("010-1234-5678",),
        extra=nocalc,
    )
    go(
        "F12 mixed number concat",
        [(4, [c("D4", "01012345678", "str", f='"0"&amp;1012345678')])],
        ("1012345678",),
        extra=nocalc,
    )
    go(
        "F13 sum large ok",
        [
            (
                4,
                [
                    c("A4", "12000000"),
                    c("B4", "35000000"),
                    c("D4", "47000000", f="SUM(A4:B4)"),
                ],
            )
        ],
        (),
        extra=nocalc,
    )


def q5():
    nocalc = [(WB, '<x:calcPr fullCalcOnLoad="1"/>', "")]
    for label, rows in [
        (
            "F1",
            [
                (
                    4,
                    [
                        c("A4", "010", "str"),
                        c("B4", "1234"),
                        c("C4", "5678"),
                        c(
                            "D4",
                            "010-1234-5678",
                            "str",
                            f='A4&amp;"-"&amp;B4&amp;"-"&amp;C4',
                        ),
                    ],
                )
            ],
        ),
        (
            "F2",
            [
                (
                    4,
                    [
                        c("A4", "김", "str"),
                        c("B4", "민수", "str"),
                        c("D4", "김민수", "str", f="A4&amp;B4"),
                    ],
                )
            ],
        ),
        (
            "F4",
            [
                (
                    4,
                    [
                        c("A4", "900101"),
                        c("B4", "1234567"),
                        c("D4", "900101-1234567", "str", f='A4&amp;"-"&amp;B4'),
                    ],
                )
            ],
        ),
        (
            "F7",
            [
                (
                    4,
                    [
                        c("A4", "minsu.kim", "str"),
                        c("B4", "example.com", "str"),
                        c("D4", "minsu.kim@example.com", "str", f='A4&amp;"@"&amp;B4'),
                    ],
                )
            ],
        ),
        (
            "F14 phone split cells w/o literal cache int",
            [
                (
                    4,
                    [
                        c("A4", "10"),
                        c("B4", "12345678"),
                        c("D4", "1012345678", f="A4*100000000+B4"),
                    ],
                )
            ],
        ),
    ]:
        needles = {"F2": ("김민수",), "F7": ("minsu.kim@example.com",)}.get(label, ())
        go(label, rows, needles, extra=nocalc)


def q6():
    def dn(name, text):
        return [
            (
                WB,
                "</x:sheets>",
                f'</x:sheets><x:definedNames><x:definedName name="{name}">{text}</x:definedName></x:definedNames>',
            )
        ]

    run("DN builtin print area", dn("_xlnm.Print_Area", "Sheet1!$A$1:$C$4"))
    run("DN user TEST4", dn("TEST4", "Sheet1!$A$1"))
    run("DN user 홍길동", dn("홍길동", "Sheet1!$A$1"), needles=("홍길동",))
    run("DN user Kim_Minsu", dn("Kim_Minsu", "Sheet1!$A$1"), needles=("Kim_Minsu",))
    run("DN text phone", dn("Contact", '"010-1234-5678"'), needles=("010-1234-5678",))
    run("DN text lostzero", dn("Contact", "1012345678"), needles=("1012345678",))
    run(
        "DN builtin w/ literal",
        dn("_xlnm.Print_Area", 'Sheet1!$A$1,"010-1234-5678"'),
        needles=("010-1234-5678",),
    )
    run("sheet default name Sheet1 ok", [])
    run(
        "sheet name 홍길동",
        [(WB, 'name="Sheet1"', 'name="홍길동"')],
        needles=("홍길동",),
    )
    run("sheet name 시트1", [(WB, 'name="Sheet1"', 'name="시트1"')])


def q7():
    source = edit(
        [
            (
                SH,
                '<x:c r="B4" s="2"><x:v>12000</x:v></x:c>',
                '<x:c r="B4"><x:v>1012345678</x:v></x:c>',
            ),
            (WB, '<x:calcPr fullCalcOnLoad="1"/>', '<x:calcPr calcId="191029"/>'),
        ]
    )
    vault = Vault()
    copy, _ = op("mask", source, vault)
    op("verify", copy, vault)
    restored, recovery = op("restore", copy, vault)
    before, issued, after = map(parts_text, (source, copy, restored))
    assert "1012345678" not in issued[SH] and "1012345678" in after[SH]
    assert (
        "13200" in before[SH] and "13200" not in issued[SH] and "13200" not in after[SH]
    )
    assert all(
        "<x:f>B4*1.1</x:f>" in archive[SH] for archive in (before, issued, after)
    )
    assert 'fullCalcOnLoad="1"' in issued[WB] and 'fullCalcOnLoad="1"' in after[WB]
    assert recovery.unresolved == 0
    print(
        "[Q7 numeric cache] verify=ok formula preserved, token restored, cache removed"
    )


def r1():
    NS = 'xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'

    def with_sheet2(rows2):
        body = "".join(
            f'<x:row r="{r}">' + "".join(cells) + "</x:row>" for r, cells in rows2
        )
        xml = f'<?xml version="1.0" encoding="UTF-8"?><x:worksheet {NS}><x:sheetData>{body}</x:sheetData></x:worksheet>'
        return [
            (
                WB,
                "</x:sheets>",
                '<x:sheet name="Sheet2" sheetId="2" r:id="rId9"/></x:sheets>',
            ),
            (
                "xl/_rels/workbook.xml.rels",
                "</Relationships>",
                '<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="/xl/worksheets/sheet2.xml" Id="rId9"/></Relationships>',
            ),
            (
                "[Content_Types].xml",
                "</Types>",
                '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
            ),
            ("ADD:xl/worksheets/sheet2.xml", None, xml),
        ]

    nocalc = [(WB, '<x:calcPr fullCalcOnLoad="1"/>', "")]
    RRN = "900101-1234567"
    # cross-sheet
    go(
        "X1 cross-sheet parts",
        [(4, [c("D4", RRN, "str", f='Sheet2!A1&amp;"-"&amp;Sheet2!B1')])],
        (RRN,),
        extra=nocalc + with_sheet2([(1, [c("A1", "900101"), c("B1", "1234567")])]),
    )
    go(
        "X2 cross-sheet masked RRN direct",
        [(4, [c("D4", "9001011234567", f="Sheet2!A1")])],
        ("9001011234567",),
        extra=nocalc + with_sheet2([(1, [c("A1", "9001011234567")])]),
    )
    # defined name
    dn = [
        (
            WB,
            "</x:sheets>",
            '</x:sheets><x:definedNames><x:definedName name="Front">Sheet1!$A$4</x:definedName></x:definedNames>',
        )
    ]
    go(
        "X3 defined name ref",
        [
            (
                4,
                [
                    c("A4", "900101"),
                    c("B4", "1234567"),
                    c("D4", RRN, "str", f='Front&amp;"-"&amp;B4'),
                ],
            )
        ],
        (RRN,),
        extra=nocalc + dn,
    )
    # array formula
    go(
        "X4 array formula",
        [
            (
                4,
                [
                    c("A4", "900101"),
                    c("B4", "1234567"),
                    f'<x:c r="D4" t="str"><x:f t="array" ref="D4">A4&amp;"-"&amp;B4</x:f><x:v>{RRN}</x:v></x:c>',
                ],
            )
        ],
        (RRN,),
        extra=nocalc,
    )
    # shared formula: D4 master (non-PII), D5 dependent with PII cache
    go(
        "X5 shared formula si",
        [
            (
                4,
                [
                    c("A4", "1"),
                    c("B4", "2"),
                    '<x:c r="D4" t="str"><x:f t="shared" ref="D4:D5" si="0">A4&amp;"-"&amp;B4</x:f><x:v>1-2</x:v></x:c>',
                ],
            ),
            (
                5,
                [
                    c("A5", "900101"),
                    c("B5", "1234567"),
                    f'<x:c r="D5" t="str"><x:f t="shared" si="0"/><x:v>{RRN}</x:v></x:c>',
                ],
            ),
        ],
        (RRN,),
        extra=nocalc,
    )
    go(
        "X5b shared, PII cache absent",
        [
            (
                4,
                [
                    c("A4", "1"),
                    c("B4", "2"),
                    '<x:c r="D4" t="str"><x:f t="shared" ref="D4:D5" si="0">A4&amp;"-"&amp;B4</x:f><x:v>1-2</x:v></x:c>',
                ],
            ),
            (
                5,
                [
                    c("A5", "900101"),
                    c("B5", "1234567"),
                    '<x:c r="D5" t="str"><x:f t="shared" si="0"/></x:c>',
                ],
            ),
        ],
        (),
        extra=nocalc,
    )
    # no cache / stale cache
    go(
        "X6 no cache",
        [
            (
                4,
                [
                    c("A4", "900101"),
                    c("B4", "1234567"),
                    '<x:c r="D4" t="str"><x:f>A4&amp;"-"&amp;B4</x:f></x:c>',
                ],
            )
        ],
        (),
        extra=nocalc,
    )
    go(
        "X7 stale cache",
        [
            (
                4,
                [
                    c("A4", "900101"),
                    c("B4", "1234567"),
                    c("D4", "0", "str", f='A4&amp;"-"&amp;B4'),
                ],
            )
        ],
        (),
        extra=nocalc,
    )
    go(
        "X8 no cache phone",
        [
            (
                4,
                [
                    c("A4", "010", "str"),
                    c("B4", "1234"),
                    c("C4", "5678"),
                    '<x:c r="D4" t="str"><x:f>A4&amp;"-"&amp;B4&amp;"-"&amp;C4</x:f></x:c>',
                ],
            )
        ],
        (),
        extra=nocalc,
    )
    go(
        "X9 no cache TEXT pad",
        [
            (
                4,
                [
                    c("A4", "105153123"),
                    '<x:c r="D4" t="str"><x:f>"0"&amp;A4&amp;"3456"</x:f></x:c>',
                ],
            )
        ],
        (),
        extra=nocalc,
    )
    # dynamic
    go(
        "X10 INDIRECT",
        [(4, [c("A4", "900101"), c("D4", "900101", f='INDIRECT("A4")')])],
        (),
        extra=nocalc,
    )
    go(
        "X11 OFFSET",
        [(4, [c("A4", "900101"), c("D4", "900101", f="OFFSET(A4,0,0)")])],
        (),
        extra=nocalc,
    )
    # conditional formatting / data validation formulas
    go(
        "X12 dataValidation formula1",
        [(4, [c("A4", "x", "str")])],
        (),
        extra=[
            (
                SH,
                "</x:worksheet>",
                '<x:dataValidations count="1"><x:dataValidation type="custom" sqref="B4"><x:formula1>A4&amp;"-"&amp;"1234567"</x:formula1></x:dataValidation></x:dataValidations></x:worksheet>',
            )
        ],
    )
    go(
        "X13 conditional formatting",
        [(4, [c("A4", "x", "str")])],
        (),
        extra=[
            (
                SH,
                "</x:worksheet>",
                '<x:conditionalFormatting sqref="A4"><x:cfRule type="expression" priority="1"><x:formula>A4="홍길동"</x:formula></x:cfRule></x:conditionalFormatting></x:worksheet>',
            )
        ],
    )


def r2():
    ACC = "352123456789"  # 12-digit non-driver (35 not 11-28)
    go(
        "N1 merged header, value in 3rd merged col",
        [(1, [c("A1", "입금 계좌", "str")]), (2, [c("C2", ACC)])],
        (ACC,),
        merge='<x:mergeCells count="1"><x:mergeCell ref="A1:C1"/></x:mergeCells>',
    )
    go(
        "N2 merged vertical header",
        [(1, [c("B1", "계좌번호", "str")]), (3, [c("B3", ACC)])],
        (ACC,),
        merge='<x:mergeCells count="1"><x:mergeCell ref="B1:B2"/></x:mergeCells>',
    )
    for lab in [
        "계좌 번호",
        "계 좌",
        "게좌번호",
        "계좌No",
        "acount",
        "Acc No",
        "account#",
        "Bank Acct.",
        "통장",
        "예금주 계좌",
        "IBAN",
    ]:
        go(
            f"N3 label {lab!r}",
            [(1, [c("B1", lab, "str")]), (2, [c("B2", ACC)])],
            (ACC,),
        )
    go("N4 label 9 cols left", [(4, [c("A4", "계좌", "str"), c("J4", ACC)])], (ACC,))
    go("N5 label other sheet only", [(4, [c("B4", ACC)])], (ACC,))
    go(
        "N6 label below value",
        [(1, [c("B1", ACC)]), (2, [c("B2", "계좌", "str")])],
        (ACC,),
    )
    # RRN labels
    for lab in [
        "주민번호",
        "주민 등록 번호",
        "주민등록번호(앞)",
        "RRN",
        "주민",
        "생년월일",
        "주민No",
    ]:
        go(
            f"N7 resident label {lab!r} 9-digit-ish",
            [(1, [c("B1", lab, "str")]), (2, [c("B2", "51531234")])],
            ("51531234",),
        )
    # overblocking
    go("O1 date serial", [(4, [c("B4", "45291")])], ())
    go("O2 yyyymmdd", [(4, [c("B4", "20231231")])], ())
    go("O3 emp 8", [(4, [c("B4", "20231234")])], ())
    rng = random.Random(7)
    for _ in range(200):
        rng.randint(10**9, 10**10 - 1)
    for n, lo in ((10, 10**9), (11, 10**10), (12, 10**11)):
        vs = [str(rng.randint(lo, lo * 10 - 1)) for _ in range(5000)]
        hit = sum(identifier_views(v)[1] for v in vs)
        print(f"random {n}-digit ints flagged identifier: {hit / 50:.1f}%")
    for v in [
        "1234567890",
        "1500000000",
        "1200000000",
        "2500000000",
        "1050000000",
        "1012000000",
        "3215000000",
        "12345678901",
    ]:
        print("amount", v, identifier_views(v)[1])
    go(
        "O4 SUM cache 10-digit amount flagged",
        [
            (
                4,
                [
                    c("A4", "1000000000"),
                    c("B4", "234567890"),
                    c("D4", "1234567890", f="SUM(A4:B4)"),
                ],
            )
        ],
        (),
    )


EXPECTED_EXCEPTIONS = {
    "A card nonluhn 4111111111111112": "public",
    "A emp8 12345678": "public",
    "A emp8b 20231234": "public",
    "A x 1588123": "public",
    "F1 phone parts concat": "block",
    "F3 literal+number RRN": "block",
    "F4 RRN parts cells": "block",
    "F5 TEXT phone of small": "block",
    "F6 arithmetic phone": "block",
    "F8 quoted escape literal": "block",
    "F9 literal split": "block",
    "F10 CHAR": "block",
    "F11 SUBSTITUTE obf": "block",
    "F12 mixed number concat": "block",
    "DN user TEST4": "block",
    "DN user 홍길동": "block",
    "DN user Kim_Minsu": "block",
    "DN text phone": "block",
    "DN text lostzero": "block",
    "DN builtin w/ literal": "block",
    "sheet name 홍길동": "block",
    "X1 cross-sheet parts": "block",
    "X3 defined name ref": "block",
    "X4 array formula": "block",
    "X5 shared formula si": "block",
    "X9 no cache TEXT pad": "block",
    "X10 INDIRECT": "block",
    "X11 OFFSET": "block",
    "X12 dataValidation formula1": "block",
    "X13 conditional formatting": "block",
    "N3 label '게좌번호'": "public",
    "N3 label 'acount'": "public",
    "N3 label 'Acc No'": "public",
    "N4 label 9 cols left": "public",
    "N5 label other sheet only": "public",
    "N6 label below value": "public",
    "N7 resident label '주민번호' 9-digit-ish": "public",
    "N7 resident label '주민 등록 번호' 9-digit-ish": "public",
    "N7 resident label '주민등록번호(앞)' 9-digit-ish": "public",
    "N7 resident label 'RRN' 9-digit-ish": "public",
    "N7 resident label '주민' 9-digit-ish": "public",
    "N7 resident label '생년월일' 9-digit-ish": "public",
    "N7 resident label '주민No' 9-digit-ish": "public",
    "O4 SUM cache 10-digit amount flagged": "block",
    "F1": "block",
    "F4": "block",
    "F14 phone split cells w/o literal cache int": "block",
}


def main():
    for probe in (q1, q2, q3, q4, q5, q6, q7, r1, r2):
        print(f"== {probe.__name__} ==")
        probe()
