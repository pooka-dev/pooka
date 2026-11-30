"""Synthetic P2 second-stage account and path variants."""

import io
import re
import unicodedata
from zipfile import ZipFile

from pipeline.file_pseudonyms import FileProtectionError, Vault, mask, restore, verify
from tests.test_file_pseudonyms import (
    _EDITOR_ACCOUNT,
    _EDITOR_FOLDER,
    _MAC_SAVE_PATH,
    _SHEET,
    _WORKBOOK,
    _edit_xlsx_part,
    _editor_workbook,
)

ACCOUNT = _EDITOR_ACCOUNT
FOLDER = _EDITOR_FOLDER


def _detect(_text):
    return []


def _fold(text):
    folded = unicodedata.normalize("NFKD", text).casefold()
    return "".join(
        ch for ch in folded if unicodedata.category(ch) != "Cf" and not ch.isspace()
    )


def _check(label, source, *, changed=None, allow_account=False):
    vault = Vault()
    try:
        copy, report = mask(source, ".xlsx", detect=_detect, vault=vault)
    except FileProtectionError as error:
        if changed is not None or vault.entries or vault.excel_paths:
            raise AssertionError(
                f"{label}: unexpected rejection or populated vault."
            ) from error
        print(f"[{label}] BLOCK {error}")
        return
    if changed is None:
        raise AssertionError(f"{label}: expected rejection.")
    assert report.changed == changed, label
    verify(copy, ".xlsx", detect=_detect, vault=vault)
    _, recovery = restore(copy, ".xlsx", vault=vault)
    assert recovery.unresolved == 0 and recovery.changed == report.changed, label
    with ZipFile(io.BytesIO(copy)) as archive:
        assert re.fullmatch(rb"pooka-xlsx-path-v1:[0-9a-f]{32}", archive.comment), label
        visible = " ".join(
            archive.read(name).decode("utf-8", "replace") for name in archive.namelist()
        )
    assert ACCOUNT not in _fold(visible), label
    assert ("acct" in _fold(visible)) == allow_account, label
    print(f"[{label}] ISSUED changed={report.changed} verify=ok")


def main():
    variants = {
        "upper": (ACCOUNT.upper(), 1),
        "fullwidth": ("".join(chr(ord(ch) + 0xFEE0) for ch in ACCOUNT), 1),
        "zero-width space": (ACCOUNT[:5] + "\u200b" + ACCOUNT[5:], 1),
        "soft hyphen": (ACCOUNT[:5] + "\u00ad" + ACCOUNT[5:], 1),
        "word joiner": (ACCOUNT[:5] + "\u2060" + ACCOUNT[5:], 1),
        "spaced": (" ".join(ACCOUNT), 1),
        "percent": ("%71%7A" + ACCOUNT[2:], None),
        "XML entity": (ACCOUNT, 1),
        "nonbreaking space": (ACCOUNT[:5] + "\u00a0" + ACCOUNT[5:], 1),
        "Cyrillic lookalike": (ACCOUNT.replace("y", "\u0443"), 0),
        "Windows path": (rf"Z:\Users\{ACCOUNT}\{FOLDER}", 1),
        "file URL": (f"file:///Users/{ACCOUNT}/", 1),
        "sentence": (f"작성자 {ACCOUNT}님 폴더 {FOLDER}", 1),
        "suffix": (ACCOUNT + "1", 1),
        "reverse": (ACCOUNT[::-1], 0),
        "combining mark": ("q\u0301" + ACCOUNT[1:], 1),
        "tab": (ACCOUNT[:5] + "\t" + ACCOUNT[5:], 1),
    }
    for label, (text, changed) in variants.items():
        source = _editor_workbook(path=_MAC_SAVE_PATH, repeats=(text,))
        if label == "XML entity":
            source = _edit_xlsx_part(
                source,
                _SHEET,
                f">{ACCOUNT}<".encode(),
                f">&#113;{ACCOUNT[1:]}<".encode(),
            )
        _check(
            label, source, changed=changed, allow_account=label == "Cyrillic lookalike"
        )

    source = _editor_workbook(path=_MAC_SAVE_PATH)
    edits = [
        ("sheet name", _WORKBOOK, b'name="Sheet1"', f'name="{ACCOUNT}"', None),
        (
            "defined name",
            _WORKBOOK,
            b"</x:workbook>",
            (
                f'<x:definedNames><x:definedName name="n">"{ACCOUNT}"</x:definedName>'
                "</x:definedNames></x:workbook>"
            ),
            None,
        ),
        ("comment", _SHEET, b"<x:sheetData", f"<!-- {ACCOUNT} --><x:sheetData", 0),
        (
            "processing instruction",
            _SHEET,
            b"<x:sheetData",
            f"<?pi {ACCOUNT}?><x:sheetData",
            0,
        ),
        (
            "core author",
            "docProps/core.xml",
            b"</cp:coreProperties>",
            f"<dc:creator>{ACCOUNT}</dc:creator></cp:coreProperties>",
            1,
        ),
        (
            "header runs",
            _SHEET,
            b"</x:worksheet>",
            (
                f"<x:headerFooter><x:oddHeader>&amp;C{ACCOUNT[:6]}&amp;B{ACCOUNT[6:]}</x:oddHeader>"
                "</x:headerFooter></x:worksheet>"
            ),
            2,
        ),
        (
            "header font",
            _SHEET,
            b"</x:worksheet>",
            (
                f'<x:headerFooter><x:oddHeader>&amp;"{ACCOUNT},Bold"x</x:oddHeader>'
                "</x:headerFooter></x:worksheet>"
            ),
            None,
        ),
    ]
    for label, part, old, new, changed in edits:
        _check(label, _edit_xlsx_part(source, part, old, new.encode()), changed=changed)
