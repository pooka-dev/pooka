"""Local structured price-notice boundaries and conservative replacement rules."""

from datetime import date
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest
from lxml import etree

from app.schemas.monitor import NoticeScope, NoticeTarget
from app.services.monitoring.notices import Candidate, parse, resolve
from pipeline.workbook.ooxml import MAIN

DAY = date(2031, 1, 31)
ROOT = Path(__file__).parent / "fixtures"


def candidate(name, text):
    return parse(Candidate(id=uuid4(), filename=name + ".txt"), "text", text.encode())


def scope(*items):
    return NoticeScope(
        origin="가상 포털",
        vendor="제비",
        workbook_id=uuid4(),
        source_ids=[],
        targets=[
            NoticeTarget(sheet="원장", cell=f"B{i}", item=item) for i, item in enumerate(items, 1)
        ],
    )


def notice(
    revision,
    *,
    posted="2030-12-15",
    period="2031-01-01 ~ 2031-01-31",
    prices="A 단가 12,000원\nB 단가 900원",
    extra="",
):
    return candidate(
        revision,
        f"출처 가상 포털\n거래처 제비\n개정 {revision}\n게시일 {posted}\n효력 기간 {period}\n{prices}\n{extra}",
    )


@pytest.mark.parametrize(
    "modification",
    [
        {"period": "2031-01-20 ~ 2031-01-31"},
        {"posted": "2030-12-01"},
        {"posted": "2031-01-15"},
        {"prices": "A 단가 13,000원"},
    ],
)
def test_replacement_uncertainty_holds_whole_workbook(modification):
    original = notice("R1")
    replacement = notice("R2", **({"posted": "2030-12-20", "extra": "대체 개정 R1"} | modification))
    assert (
        resolve(scope("A", "B"), DAY, [original, replacement], {}).reason == "AMBIGUOUS_REPLACEMENT"
    )


def test_explicit_full_replacement_and_item_inheritance():
    for prices, extra, selected_b in [
        ("A 단가 13,000원\nB 단가 800원", "", "R2"),
        ("A 단가 13,000원", "승계 항목 B", "R1"),
    ]:
        original = notice("R1")
        replacement = notice(
            "R2", posted="2030-12-20", prices=prices, extra="대체 개정 R1\n" + extra
        )
        result = resolve(scope("A", "B"), DAY, [original, replacement], {})
        assert not result.reason
        assert result.selected == {
            "A": replacement.id,
            "B": original.id if selected_b == "R1" else replacement.id,
        }


@pytest.mark.parametrize(
    ("posted", "extra", "reason"),
    [
        ("2031-02-01", "", "NO_EFFECTIVE_NOTICE"),
        ("2030-12-01", "철회일 2031-01-31", "NO_EFFECTIVE_NOTICE"),
        ("2030-12-01", "비고 다음 통지까지 미적용", "UNSTRUCTURED_NOTE"),
    ],
)
def test_posting_withdrawal_and_conditional_price(posted, extra, reason):
    assert resolve(scope("A"), DAY, [notice("R1", posted=posted, extra=extra)], {}).reason == reason


def test_notice_dates_cross_calendar_year():
    previous = notice("R1", period="2030-12-01 ~ 2030-12-31")
    current = notice("R2")
    for day, expected in [(date(2030, 12, 31), previous), (date(2031, 1, 1), current)]:
        result = resolve(
            scope("A"), day, [c.model_copy(deep=True) for c in (previous, current)], {}
        )
        assert result.selected == {"A": expected.id}


def test_xlsx_notice_literal_date_cells():
    records = [
        ("출처", "가상 포털"),
        ("거래처", "제비"),
        ("개정", "R2"),
        ("게시일", date(2030, 12, 14)),
        ("효력 기간", date(2031, 1, 1), date(2031, 1, 31)),
        ("A", "단가", 15000),
    ]
    sheet = etree.Element(MAIN + "worksheet", nsmap={None: MAIN[1:-1]})
    data = etree.SubElement(sheet, MAIN + "sheetData")
    for i, record in enumerate(records, 1):
        row = etree.SubElement(data, MAIN + "row", r=str(i))
        for col, v in zip("ABC", record):
            cell = etree.SubElement(row, MAIN + "c", r=f"{col}{i}")
            if isinstance(v, date):
                cell.set("s", "1")
                etree.SubElement(cell, MAIN + "v").text = str((v - date(1899, 12, 30)).days)
            elif isinstance(v, int):
                etree.SubElement(cell, MAIN + "v").text = str(v)
            else:
                cell.set("t", "inlineStr")
                etree.SubElement(etree.SubElement(cell, MAIN + "is"), MAIN + "t").text = v
    buf = BytesIO()
    with ZipFile(ROOT / "documents/master.xlsx") as source, ZipFile(buf, "w") as dest:
        for part in source.namelist():
            content = source.read(part)
            if part == "xl/workbook.xml":
                content = content.replace(b"Sheet1", "공지".encode())
            elif part == "xl/worksheets/sheet1.xml":
                content = etree.tostring(sheet)
            elif part == "xl/styles.xml":
                content = f'<styleSheet xmlns="{MAIN[1:-1]}"><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>'.encode()
            dest.writestr(part, content)
    c = parse(Candidate(id=uuid4(), filename="notice.xlsx"), "xlsx", buf.getvalue())
    assert (c.reason, c.posted, c.start, c.end) == ("", date(2030, 12, 14), date(2031, 1, 1), DAY)
    assert c.prices["A"].location == "공지!C6" and c.prices["A"].value == 15000


@pytest.mark.parametrize(
    ("prices", "extra", "period", "choose_one"),
    [
        (
            "A 단가 13,000원\nB 단가 800원",
            "이 정정 공지는 같은 효력 기간의 R1을 대체합니다.",
            "2031-01-01 ~ 종료일 없음",
            False,
        ),
        ("A 단가 13,000원", "대체 개정 R1", "2031-01-01 ~ 2031-01-31", True),
        (
            "A 단가 13,000원\nB 단가 800원",
            "대체 개정 R1\n승계 항목 C",
            "2031-01-01 ~ 2031-01-31",
            False,
        ),
        (
            "A 단가 13,000원\nB 단가 800원",
            "대체 개정 R1\n비고 적용 보류",
            "2031-01-01 ~ 2031-01-31",
            False,
        ),
    ],
)
def test_replacement_requires_consistent_claims_for_all_requested_items(
    prices, extra, period, choose_one
):
    original = notice("R1")
    correction = notice("R2", posted="2030-12-20", prices=prices, extra=extra, period=period)
    choices = {"A": correction.id} if choose_one else {}
    result = resolve(scope("A", "B"), DAY, [original, correction], choices)
    assert result.reason == "AMBIGUOUS_REPLACEMENT"


def test_explicit_correction_remains_effective_after_original_expires():
    original = notice("R1")
    correction = notice(
        "R2", posted="2030-12-20", extra="대체 개정 R1", period="2031-01-01 ~ 종료일 없음"
    )
    result = resolve(scope("A"), date(2031, 2, 1), [original, correction], {})
    assert result.reason == "" and result.selected == {"A": correction.id}
    assert original.reason == "OUTSIDE_PERIOD"
    wrong = original.model_copy(update={"origin": "다른 포털", "reason": ""})
    assert (
        resolve(scope("A"), date(2031, 2, 1), [wrong, correction], {}).reason
        == "AMBIGUOUS_REPLACEMENT"
    )


def test_extension_cannot_borrow_an_expired_parent_price():
    original = notice("R1")
    correction = notice(
        "R2",
        posted="2030-12-20",
        prices="A 단가 13,000원",
        extra="대체 개정 R1\n승계 항목 B",
        period="2031-01-01 ~ 종료일 없음",
    )
    result = resolve(scope("A", "B"), date(2031, 2, 1), [original, correction], {})
    assert result.reason == "NO_EFFECTIVE_NOTICE"
    assert result.selected == {"A": correction.id}
