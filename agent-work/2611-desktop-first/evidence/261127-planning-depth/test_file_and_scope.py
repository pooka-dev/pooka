"""Synthetic observations for the PM review. No account, model or network required."""

import csv
import io
import re

import pytest
from pipeline.file_pseudonyms import Vault, mask, restore, verify
from pipeline.web import compare_snapshots


def sample_names(text):
    return [match.span() for match in re.finditer(r"SAMPLE_(?:ALFA|BETA)", text)]


@pytest.mark.parametrize("swap_contacts,correct_pairs", [(False, 2), (True, 0)])
def test_edited_csv_restoration(swap_contacts, correct_pairs):
    original = b"order,contact,fee\nA,SAMPLE_ALFA,12000\nB,SAMPLE_BETA,14000\n"
    vault = Vault()
    masked, _ = mask(original, ".csv", detect=sample_names, vault=vault)
    header, row_a, row_b = list(csv.reader(io.StringIO(masked.decode())))
    row_a[2], row_b[2] = "15000", "16000"
    if swap_contacts:
        row_a[1], row_b[1] = row_b[1], row_a[1]
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows([header, row_b, row_a])
    edited = buffer.getvalue().encode()

    verify(edited, ".csv", detect=sample_names, vault=vault)
    restored, counts = restore(edited, ".csv", vault=vault)
    assert (counts.changed, counts.unresolved) == (2, 0)
    rows = list(csv.DictReader(io.StringIO(restored.decode())))
    assert [(row["order"], row["fee"]) for row in rows] == [
        ("B", "16000"),
        ("A", "15000"),
    ]
    expected = {"A": "SAMPLE_ALFA", "B": "SAMPLE_BETA"}
    assert (
        sum(row["contact"] == expected[row["order"]] for row in rows) == correct_pairs
    )


def test_restoring_a_file_created_after_the_backup():
    vault = Vault()
    before, _ = mask(b"SAMPLE_ALFA", ".txt", detect=sample_names, vault=vault)
    backup = Vault(vault.entries)
    original = b"SAMPLE_ALFA and SAMPLE_BETA"
    after, _ = mask(original, ".txt", detect=sample_names, vault=vault)

    assert restore(before, ".txt", vault=backup)[0] == b"SAMPLE_ALFA"
    partial, counts = restore(after, ".txt", vault=backup)
    assert (counts.changed, counts.unresolved) == (1, 1)
    assert partial != original
    complete, counts = restore(after, ".txt", vault=vault)
    assert (counts.changed, counts.unresolved) == (2, 0)
    assert complete == original


def test_portal_comparison_knows_only_the_recorded_account_label():
    scope = {
        "room": "sample",
        "account": "A",
        "url": "https://portal.invalid/notice",
        "selector": "#notice",
        "response_scope": None,
    }
    changed_account = {**scope, "account": "B"}
    assert (
        compare_snapshots(scope, scope, scope, "A 12000", "B 15000").kind == "changed"
    )
    assert (
        compare_snapshots(scope, changed_account, scope, "A 12000", "B 15000").kind
        == "scope_mismatch"
    )
    assert compare_snapshots(scope, scope, scope, "12000", "12000").kind == "unchanged"
