import json
import platform
import re
import socket
import ssl
import subprocess
import sys
from pathlib import Path

import pytest

from evals.document_detection_replay.measure import measure, summarize
from evals.document_detection_replay.native_probe import verify_native_egress
from evals.document_detection_replay.replay import APP_INSTRUCTION, HERE, workbook_bytes
from evals.document_detection_replay.transport import Receiver


def span(span_id, kind, start, end, category="protected"):
    return {"id": span_id, "kind": kind, "start": start, "end": end, "category": category}


def test_actual_projection_scores_repeated_and_partial_spans_at_original_offsets():
    original = "📝 Nuri Gale / Nuri Gale / Nuri Gale / TEAM-100."
    field = {
        "id": "notice",
        "spans": [
            *(
                span(f"name-{i}", "PER", m.start(), m.end())
                for i, m in enumerate(re.finditer("Nuri Gale", original), 1)
            ),
            span("public-item", "ITEM", original.index("TEAM-100"), original.index("."), "public"),
        ],
    }
    masked = "📝 [P1#a1] / Nuri [P2#a1] / Nuri Gale / TEAM-[T1#a1]."
    result = measure(field, original, masked)

    assert [s["status"] for s in result] == [
        "masked",
        "partial_miss",
        "full_miss",
        "false_positive",
    ]
    assert summarize(result) == {
        "ITEM": {"false_positive": 1},
        "PER": {"masked": 1, "partial_miss": 1, "full_miss": 1},
    }


def test_adjacent_tokens_mask_the_whole_span_even_if_their_internal_boundary_is_ambiguous():
    field = {"id": "edit", "spans": [span("address", "ADDR", 0, 4)]}

    result = measure(field, "Cell: 서해가람", "Cell: [A1#a1][A2#a1]", offset=len("Cell: "))

    assert result[0]["status"] == "masked"


def test_scoring_rejects_ambiguous_gold_and_any_non_token_change():
    field = {"id": "notice", "spans": [span("name", "PER", 2, 3)]}

    with pytest.raises(RuntimeError, match="unique gold verdicts"):
        measure(field, "A B B D", "[P1#a1]B[P2#a1]")
    with pytest.raises(RuntimeError, match="unique gold verdicts"):
        measure(field, "BA B C D", "BA B C E")


def test_replay_fixture_has_stable_span_offsets_and_controls():
    corpus = json.loads((HERE / "corpus.json").read_text())
    assert corpus["schema_version"] == 1
    assert len(corpus["cases"]) == len({case["id"] for case in corpus["cases"]}) == 13
    assert {case["language"] for case in corpus["cases"]} == {"ko", "en", "mixed", "und"}
    for case in corpus["cases"]:
        assert case["evidence"][0]["text"] == "16000"
        assert any(not field.get("selected", True) for field in case["evidence"])
        assert workbook_bytes(case).startswith(b"PK")
        for field in case["evidence"] + ([case["edit"]] if "edit" in case else []):
            assert field["text"] != APP_INSTRUCTION
            assert len(field["spans"]) == len({item["id"] for item in field["spans"]})
            for item in field["spans"]:
                assert 0 <= item["start"] < item["end"] <= len(field["text"])
                assert field["text"][item["start"] : item["end"]].strip()


def test_receiver_counts_connections_that_fail_before_https():
    with Receiver(ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)) as receiver:
        with socket.create_connection(receiver.server_address, timeout=5):
            pass
        with pytest.raises(ssl.SSLError):
            receiver.get_request()

        assert receiver.connections == 1
        assert not receiver.receipts


def test_loopback_sidecar_blocks_datagrams_and_direct_resolver_calls(tmp_path):
    # A regression can contact only this test's own socket or the numeric loopback address.
    probe = tmp_path / "probe.py"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sink:
        sink.bind(("127.0.0.1", 0))
        probe.write_text(
            f"""
import _socket
import socket

def blocked(call, *args):
    try:
        call(*args)
    except PermissionError:
        return True
    return False

with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
    datagram = blocked(client.sendto, b"synthetic", {sink.getsockname()!r})
resolver = blocked(_socket.getaddrinfo, "127.0.0.2", 0, 0, 0, 0, socket.AI_NUMERICHOST)
assert datagram and resolver, (datagram, resolver)
"""
        )
        subprocess.run(
            [
                sys.executable,
                str(HERE / "loopback_sidecar.py"),
                str(probe),
                "1",
                "unused-trust-root",
                "unused-officecli",
                "-",
            ],
            check=True,
            timeout=10,
        )


@pytest.mark.skipif(
    platform.system() != "Darwin" or platform.machine() != "arm64",
    reason="replay Seatbelt policy requires macOS arm64",
)
def test_native_socket_egress_is_limited_to_the_receivers_ipv4_tcp_port(tmp_path: Path) -> None:
    result = verify_native_egress(Path(sys.executable), tmp_path)

    receivers = ("allowed_tcp4", "other_tcp4_port", "same_port_tcp6", "same_port_udp4")
    assert [result["audit_python"][name]["receipts"] for name in receivers] == [1, 0, 0, 0]
    assert [result["audit_native"][name]["receipts"] for name in receivers] == [1, 1, 1, 1]
    assert [result["seatbelt_native"][name]["receipts"] for name in receivers] == [1, 0, 0, 0]
