"""Run from backend with python -m evals.protected_documents. Uses no accounts or network."""

import argparse
import json
import re
import time
from pathlib import Path

from app.services.protected_runtime import DocumentVault, alias_candidates
from app.services.protected_runtime.ner import active_profile, ner_spans


def measure(*, with_ner: bool = False) -> dict[str, int | float]:
    cases = json.loads(Path(__file__).with_name("protected_document_cases.json").read_text())
    counters = dict.fromkeys(
        (
            "pii_spans",
            "missed_spans",
            "public_values",
            "masked_public",
            "roundtrips",
            "roundtrip_failures",
            "alias_pairs",
            "approved_links",
            "false_links",
            "suggested_for_review",
        ),
        0,
    )
    if with_ner and active_profile()[0] is None:
        raise ValueError("Configure the trained NER manifest first")
    start = time.perf_counter()
    for row in cases["mask"]:
        with DocumentVault(row.get("dictionary")) as vault:
            masked = vault.mask(
                row["text"],
                header=row.get("header"),
                entities=ner_spans(row["text"]) if with_ner else (),
            )
            covered, original_index, cursor = set(), 0, 0
            for match in re.finditer(r"\[PII:[A-Z]+_[a-f0-9]+_[0-9]+\]", masked):
                original_index += match.start() - cursor
                size = len(vault.restore(match[0]))
                covered.update(range(original_index, original_index + size))
                original_index += size
                cursor = match.end()
            for sensitive in row["sensitive"]:
                counters["pii_spans"] += 1
                begin = row["text"].index(sensitive)
                counters["missed_spans"] += int(
                    any(index not in covered for index in range(begin, begin + len(sensitive)))
                )
            for public in row.get("public", []):
                counters["public_values"] += 1
                counters["masked_public"] += int(public not in masked)
            counters["roundtrips"] += 1
            counters["roundtrip_failures"] += int(vault.restore(masked) != row["text"])
    for row in cases["alias"]:
        a, b = row["alias"], row["canonical"]
        approved = row["approved"]
        with DocumentVault({a: "ORG", b: "ORG"}, {a: b} if approved else {}) as vault:
            linked = vault.mask(a) == vault.mask(b)
            counters["alias_pairs"] += 1
            counters["approved_links"] += int(linked and approved)
            counters["false_links"] += int(linked and not approved)
            counters["suggested_for_review"] += int(
                bool(alias_candidates(a, [b], "ORG")) and not approved
            )
    return {**counters, "elapsed_ms": round(1000 * (time.perf_counter() - start), 2)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-ner", action="store_true")
    print(json.dumps(measure(with_ner=parser.parse_args().with_ner), indent=2, ensure_ascii=False))
