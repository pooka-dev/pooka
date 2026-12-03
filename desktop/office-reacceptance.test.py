"""Regression checks for the Office evidence harness, independent of Electron."""

import hashlib
import json
import plistlib
import runpy
import subprocess
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
CLI = HERE / "acceptance-evidence.py"
MARKER = "sample-evidence@example.test"
HARNESS = runpy.run_path(str(HERE / "office-reacceptance.py"))
AUDIT = HARNESS["AUDIT"]
RESAVE = HARNESS["RESAVE"]
RUNTIME = HARNESS["RUNTIME"]
FIXTURES = HARNESS["FIXTURES"]
MANIFEST = json.loads((FIXTURES / "manifest.json").read_bytes())["samples"]


class OfficeEvidenceTests(unittest.TestCase):
    def test_checked_in_inputs_match_hash_and_positive_controls(self):
        self.assertEqual(len({sample["file"] for sample in MANIFEST}), len(MANIFEST))
        for sample in MANIFEST:
            with self.subTest(file=sample["file"]):
                HARNESS["preflight"]({}, sample, FIXTURES / sample["file"], False)

    def test_marker_scan_finds_encoded_split_and_normalized_residuals(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fixture.docx"
            with ZipFile(path, "w") as archive:
                archive.writestr(
                    "word/document.xml", "<doc><r>김</r><r>&#8203;민수</r></doc>"
                )
                archive.writestr("docProps/core.xml", '<doc author="김민수"/>')
                archive.writestr("utf16.bin", "김민수".encode("utf-16-le"))
                archive.writestr("utf16-gap.bin", "김\u200b민수".encode("utf-16-be"))
                archive.comment = "김민수".encode()
            find = HARNESS["marker_locations"]
            self.assertEqual(find(path, "김\uffa0민수"), [])
            self.assertEqual(
                set(find(path, "김\uffa0민수", variants=True)),
                {
                    "word/document.xml",
                    "docProps/core.xml",
                    "utf16.bin",
                    "utf16-gap.bin",
                    "ZIP comment",
                },
            )

    def test_resave_requires_original_marker_and_optional_part(self):
        word = next(
            sample for sample in MANIFEST if sample["file"] == "user-fields.docx"
        )
        extended = next(
            sample
            for sample in MANIFEST
            if sample["file"] == "comments-extended-block.docx"
        )
        empty = FIXTURES / "structure.docx"
        with self.assertRaisesRegex(ValueError, "Input marker lost"):
            HARNESS["preflight"]({}, dict(word, anchors=[]), empty, True)
        with self.assertRaisesRegex(ValueError, "Input structure missing"):
            HARNESS["preflight"]({}, extended, empty, True)

    def test_block_needs_product_rejection_without_a_copy(self):
        sample = {"expected": "block", "blockDetail": RESAVE["IMMUTABLE"]}
        for status, code, data, detail, passed in (
            (400, "FILE_PROTECTION_REJECTED", False, RESAVE["IMMUTABLE"], True),
            (400, "FILE_PROTECTION_REJECTED", False, RESAVE["UNSUPPORTED"], False),
            (400, "FILE_NER_REQUIRED", False, RESAVE["IMMUTABLE"], False),
            (400, "FILE_PROTECTION_REJECTED", True, RESAVE["IMMUTABLE"], False),
            (500, "FILE_PROTECTION_REJECTED", False, RESAVE["IMMUTABLE"], False),
            (200, None, True, None, False),
        ):
            with self.subTest(status=status, code=code, has_data=data):
                row = {
                    "issues": [],
                    "operations": {
                        "mask": {
                            "status": status,
                            "code": code,
                            "hasData": data,
                            "detail": detail,
                        }
                    },
                }
                HARNESS["assess"](row, sample, [], None)
                self.assertEqual(not row["issues"], passed)

    def test_default_parts_need_matching_rejection_to_be_neutral(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "structure.xlsx"
            with ZipFile(path, "w") as archive:
                with ZipFile(FIXTURES / path.name) as original:
                    for name in original.namelist():
                        archive.writestr(name, original.read(name))
                archive.writestr("xl/calcChain.xml", "<calcChain/>")
            sample = next(item for item in MANIFEST if item["file"] == path.name)
            specific = RESAVE["UNSUPPORTED"] + " [xl/calcChain.xml]"
            for detail, verdict in (
                (specific, "editor-limitation"),
                (RESAVE["UNSUPPORTED"], None),
                (RESAVE["IMMUTABLE"], None),
                (specific + " + other reason", None),
            ):
                row = {
                    "expected": sample["nativeExpected"],
                    "issues": [],
                    "operations": {
                        "mask": {
                            "status": 400,
                            "code": "FILE_PROTECTION_REJECTED",
                            "detail": detail,
                            "hasData": False,
                        },
                    },
                }
                HARNESS["preflight"](row, sample, path, True)
                self.assertEqual(
                    row["nativeLimitationsInInput"][0]["part"], "xl/calcChain.xml"
                )
                HARNESS["assess"](row, sample, [], None)
                self.assertEqual(row.get("caseVerdict"), verdict)
                self.assertEqual(bool(row["issues"]), verdict is None)
            with ZipFile(path, "a") as archive:
                archive.writestr("xl/media/image1.png", b"synthetic")
            row = {
                "expected": "pass",
                "issues": [],
                "operations": {
                    "mask": {
                        "status": 400,
                        "code": "FILE_PROTECTION_REJECTED",
                        "detail": specific,
                        "hasData": False,
                    },
                },
            }
            HARNESS["preflight"](row, sample, path, True)
            HARNESS["assess"](row, sample, [], None)
            self.assertEqual(row["unexpectedParts"], ["xl/media/image1.png"])
            self.assertTrue(row["issues"])

    def test_observation_cannot_suppress_a_fragment_leak(self):
        sample = next(item for item in MANIFEST if item["expected"] == "observe")
        source = FIXTURES / sample["file"]
        row = {
            "issues": [],
            "overMask": [],
            "operations": {
                "mask": {
                    "status": 200,
                    "hasData": True,
                    "artifact": source.name,
                    "changed": 1,
                },
                "verify": {"status": 200},
                "restore": {"status": 200, "artifact": source.name, "changed": 1},
            },
        }
        anchors = HARNESS["preflight"](row, sample, source, False)
        HARNESS["assess"](row, sample, anchors, FIXTURES, source)
        self.assertGreater(row["partialResidualCount"], 0)
        self.assertIn(
            "Original or partial marker remains in the masked archive", row["issues"]
        )

    def test_copies_drop_specified_parts_and_restores_keep_them_dropped(self):
        sample = next(
            item for item in MANIFEST if item["file"] == "creator-structure.hwpx"
        )
        source = FIXTURES / sample["file"]
        reported = sorted(item["reported"] for item in sample["removed"])
        creator = '<opf:meta name="creator" content="공개"/>'.encode()
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            with ZipFile(source) as archive:
                parts = {
                    name: archive.read(name)
                    for name in archive.namelist()
                    if name != "Preview/PrvText.txt"
                }
            self.assertEqual(parts["Contents/content.hpf"].count(creator), 1)
            parts["Contents/content.hpf"] = parts["Contents/content.hpf"].replace(
                creator, b""
            )
            variants = {
                "copy.hwpx": parts,
                "renamed.hwpx": parts
                | {
                    "Contents/content.hpf": parts["Contents/content.hpf"].replace(
                        b'content="kordoc"', b'content="other"'
                    )
                },
            }
            for name, members in variants.items():
                with ZipFile(output / name, "w") as archive:
                    for part, data in members.items():
                        archive.writestr(part, data)

            def issues(artifact, removed_parts):
                row = {
                    "issues": [],
                    "overMask": [],
                    "operations": {
                        "mask": {
                            "status": 200,
                            "hasData": True,
                            "artifact": artifact,
                            "changed": 1,
                            "removedParts": removed_parts,
                        },
                        "verify": {"status": 200},
                        "restore": {"status": 200, "artifact": artifact, "changed": 1},
                    },
                }
                anchors = HARNESS["preflight"](row, sample, source, False)
                HARNESS["assess"](row, sample, anchors, output, source)
                return row["issues"]

            self.assertEqual(issues("copy.hwpx", reported), [])
            self.assertEqual(
                issues("copy.hwpx", reported[1:]),
                ["Removed parts differ from the fixture expectation"],
            )
            self.assertIn(
                "Restored logical text or attributes differ from the input",
                issues("renamed.hwpx", reported),
            )
            (output / "input.hwpx").write_bytes(source.read_bytes())
            kept = issues("input.hwpx", reported)
            self.assertIn("ZIP part set changed during restore", kept)
            self.assertIn(
                "Removed structure remains after restore: "
                "['Contents/content.hpf:creator', 'Preview/PrvText.txt']",
                kept,
            )

    def test_network_summary_excludes_addresses_and_gates_connected_hosts(self):
        raw = (
            "lo0: flags=8049<UP,LOOPBACK,RUNNING> mtu 16384\n"
            "\tinet 127.0.0.1 netmask 0xff000000\n"
            "en1: flags=8863<UP,RUNNING> mtu 1500\n"
            "\tether 12:13:14:15:16:17\n\tinet 192.0.2.42\n\tstatus: active\n"
        )
        routes = "Routing tables\nInternet:\ndefault 192.0.2.1 UGSc en1\n"
        connected = dict(
            RUNTIME["public_network"](RUNTIME["mac_network"](raw, routes)),
            available=True,
        )
        self.assertEqual(
            connected["interfaces"][1],
            {"name": "en1", "active": True, "loopback": False},
        )
        self.assertNotIn("192.0.2", json.dumps(connected))
        self.assertNotIn("12:13", json.dumps(connected))
        offline = dict(connected, activeNonLoopback=False, defaultRoutePresent=False)
        gate = RUNTIME["network_gate"]
        for snapshot in (
            connected,
            dict(offline, defaultRoutePresent=True),
            dict(offline, activeNonLoopback=True),
        ):
            self.assertTrue(
                gate(
                    {"policy": "operator-network", "before": offline, "after": snapshot}
                )
            )
        self.assertIsNone(
            gate({"policy": "operator-network", "before": offline, "after": offline})
        )
        self.assertIsNone(
            gate(
                {
                    "policy": "seatbelt-ipv4-loopback-tcp",
                    "before": connected,
                    "after": connected,
                }
            )
        )
        self.assertTrue(
            gate({"policy": "operator-network", "before": offline, "after": {}})
        )

    def test_macos_network_gate_ignores_link_local_system_tunnels(self):
        offline = (
            "lo0: flags=8049<UP,LOOPBACK,RUNNING> mtu 16384\n"
            "\tinet 127.0.0.1 netmask 0xff000000\n\tinet6 ::1 prefixlen 128\n"
            "en1: flags=8863<UP,RUNNING> mtu 1500\n"
            "\tinet 169.254.3.1 netmask 0xffff0000\n\tstatus: active\n"
        ) + "".join(
            f"utun{index}: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1500\n"
            f"\tinet6 fe80::10%utun{index} prefixlen 64 scopeid 0x{index + 10:x}\n"
            for index in range(4)
        )
        offline_routes = (
            "Routing tables\nInternet:\ndefault 169.254.3.2 UGSc en1\nInternet6:\n"
        ) + "".join(
            f"default fe80::%utun{index} UGcIg utun{index}\n" for index in range(4)
        )
        for name, interfaces, routes, expected_active, expected_route in (
            ("offline plus utun0-3", offline, offline_routes, False, False),
            (
                "connected Wi-Fi",
                offline.replace("169.254.3.1", "192.0.2.42"),
                offline_routes.replace("169.254.3.2", "192.0.2.1"),
                True,
                True,
            ),
            (
                "VPN tunnel",
                offline.replace("fe80::10%utun2", "2001:db8:2::2"),
                offline_routes,
                True,
                False,
            ),
            (
                "global IPv6 without IPv4",
                offline.replace(
                    "inet 169.254.3.1 netmask 0xffff0000",
                    "inet6 2001:db8::30 prefixlen 64",
                ),
                offline_routes + "default fe80::1%en1 UGSc en1\n",
                True,
                False,
            ),
            (
                "non-local default gateway alone",
                offline,
                offline_routes + "default 2001:db8::1 UGSc en1\n",
                False,
                True,
            ),
        ):
            with self.subTest(name=name):
                snapshot = dict(
                    RUNTIME["public_network"](
                        RUNTIME["mac_network"](interfaces, routes)
                    ),
                    available=True,
                )
                self.assertEqual(snapshot["activeNonLoopback"], expected_active)
                self.assertEqual(snapshot["defaultRoutePresent"], expected_route)
                issue = RUNTIME["network_gate"](
                    {
                        "policy": "operator-network",
                        "before": snapshot,
                        "after": snapshot,
                    }
                )
                self.assertEqual(bool(issue), expected_active or expected_route)

    def test_logical_roundtrip_compares_all_text_keeps_run_boundaries_flexible(self):
        with tempfile.TemporaryDirectory() as folder:
            files = [Path(folder) / name for name in ("a.docx", "b.docx", "c.docx")]
            for path, text in zip(
                files,
                (
                    "<p author='sample'><r><t>pu</t></r><r><t>blic</t></r></p><p><t>one</t></p>",
                    "<p author='sample'><r><t>public</t></r><r><t/></r></p><p><t>one</t></p>",
                    "<p author='sample'><r><t>public</t></r><r><t/></r></p><p><t>two</t></p>",
                ),
                strict=True,
            ):
                with ZipFile(path, "w") as archive:
                    archive.writestr(
                        "word/document.xml", f"<document>{text}</document>"
                    )
            self.assertEqual(RESAVE["changed_text_parts"](*files[:2]), [])
            self.assertEqual(
                RESAVE["changed_text_parts"](files[0], files[2]), ["word/document.xml"]
            )

    def test_audit_detects_user_path_written_as_utf16_and_uri(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "vault.sqlite").write_bytes("C:/Users/A USER".encode("utf-16-le"))
            (root / "evidence.json").write_text("C:/Users/A%20User", encoding="utf-8")
            result = AUDIT["scan"](root, {1: "C:\\Users\\A User"})
            self.assertEqual(
                {entry["file"] for entry in result["matches"]},
                {"vault.sqlite", "evidence.json"},
            )
            self.assertEqual(result["issues"], [])

    def test_operator_audit_fails_on_initials_attribute_without_matching_word_fragments(
        self,
    ):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "source.docx"
            private = root / "private.txt"
            private.write_text("initials:AB", encoding="utf-8")
            out = root / "output"
            out.mkdir()
            (out / "evidence.json").write_text('{"table":"sample"}', encoding="utf-8")
            with ZipFile(path, "w") as archive:
                archive.writestr("word/document.xml", '<doc initials="a&#66;"/>')
            evidence = HARNESS["operator_audit"](private, [path], out)
            self.assertEqual(evidence["matches"], [{"markerLine": 1}])
            self.assertEqual(evidence["issues"], [])

    def test_dmg_linkage_rejects_payload_outside_reported_mount(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            installer = root / "candidate.dmg"
            installer.write_bytes(b"synthetic image")
            mount = root / "mounted"
            installed, source = [
                base / "pooka.app/Contents/MacOS/pooka"
                for base in (root / "installed", mount)
            ]
            for executable in (installed, source):
                executable.parent.mkdir(parents=True)
                executable.write_bytes(b"synthetic executable")
                runtime = executable.parents[1] / "Resources/runtime"
                runtime.mkdir(parents=True)
                (runtime / "desktop-release.json").write_text("{}", encoding="utf-8")
            sha = HARNESS["EVIDENCE"]["sha256"]
            manifest_hash = sha(
                installed.parents[1] / "Resources/runtime/desktop-release.json"
            )
            report = {
                "installer": {"file": str(installer), "sha256": sha(installer)},
                "executable": str(installed.resolve()),
                "executableSha256": sha(installed),
                "bundle": {
                    "releaseManifestSha256": manifest_hash,
                    "release": {"source_commit": "synthetic"},
                },
            }
            data = {
                "installerSha256": sha(installer),
                "sourceCommit": "synthetic",
                "executableSha256": sha(installed),
                "releaseManifestSha256": manifest_hash,
                "installedPath": str(installed),
                "mountedExecutable": str(source),
                "method": "synthetic",
            }
            inventory = {
                "images": [
                    {
                        "image-path": str(installer),
                        "system-entities": [{"mount-point": str(mount)}],
                    }
                ]
            }
            record = root / "record.json"
            record.write_text(json.dumps(data), encoding="utf-8")
            with (
                patch.object(HARNESS["platform"], "system", return_value="Darwin"),
                patch.object(
                    HARNESS["subprocess"],
                    "run",
                    return_value=SimpleNamespace(stdout=plistlib.dumps(inventory)),
                ),
            ):
                self.assertTrue(
                    HARNESS["installed_from"](record, report)[
                        "verifiedAgainstMountedDmg"
                    ]
                )
                data["mountedExecutable"] = str(installed)
                record.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "outside the supplied DMG"):
                    HARNESS["installed_from"](record, report)

    def test_true_ner_proof_requires_absence_round_trip_and_real_mask(self):
        sample = {"markers": [{"label": "name", "nerOnly": True}]}
        row = {
            "file": "x",
            "observed": "mask",
            "operations": {"verify": {"status": 200}, "restore": {"status": 200}},
            "markers": [
                {
                    "inputParts": ["a"],
                    "restoredParts": ["a"],
                    "maskedParts": ["a"],
                    "partialResidualParts": {},
                }
            ],
        }
        args = [(row, sample, None, None)]
        self.assertEqual(HARNESS["ner_proofs"](args), [])
        row["markers"][0]["maskedParts"] = []
        self.assertEqual(HARNESS["ner_proofs"](args), [{"file": "x", "marker": "name"}])
        row["observed"] = "pass"
        self.assertEqual(HARNESS["ner_proofs"](args), [])

    def test_telemetry_probe_matches_empty_stores_too(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            self.assertEqual(HARNESS["storage_entries"](home), [])
            (home / "AppData" / ".ONNXRuntime").mkdir(parents=True)
            self.assertEqual(
                HARNESS["storage_entries"](home),
                [str(Path("AppData") / ".ONNXRuntime")],
            )


def package(members):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in members:
            archive.writestr(name, data)
    return buffer.getvalue()


class AcceptanceEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)
        self.document = self.folder / "fixture.docx"

    def cli(self, *arguments, error=None):
        result = subprocess.run(
            [sys.executable, "-I", "-B", CLI, *arguments],
            capture_output=True,
            text=True,
            check=False,
        )
        if error is not None:
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn(error, result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_identity_requires_version_commit_and_veilkit(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=HERE, text=True).strip()

        commit = git("rev-parse", "HEAD")
        identity = {
            "app_version": json.loads(git("show", f"{commit}:desktop/package.json"))[
                "version"
            ],
            "source_commit": commit,
            "veilkit_version": json.loads(
                git("show", f"{commit}:desktop/veilkit-lock.json")
            )["version"],
        }
        manifest = self.folder / "manifest.json"
        manifest.write_text(json.dumps(identity), encoding="utf-8")
        self.assertEqual(
            self.cli("identity", manifest, "--ref", commit)["source_commit"], commit
        )
        for field in identity:
            with self.subTest(field=field):
                manifest.write_text(
                    json.dumps({k: v for k, v in identity.items() if k != field})
                )
                self.cli("identity", manifest, "--ref", commit, error=field)

    def test_recorded_digest_must_match_download(self):
        path = self.folder / "sample.txt"
        path.write_bytes(b"synthetic download")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(self.cli("sha256", path), {str(path): digest})
        self.assertEqual(self.cli("unchanged", digest, path), {str(path): digest})
        path.write_bytes(b"synthetic edit")
        self.cli("unchanged", digest, path, error="expected")

    def test_positive_control_can_select_a_part_but_absence_requires_all_parts(self):
        self.document.write_bytes(
            package(
                [
                    ("word/document.xml", "<doc/>"),
                    ("docProps/core.xml", f"<author>{MARKER}</author>"),
                ]
            )
        )
        args = ["present", MARKER, self.document, "--part"]
        self.assertEqual(
            self.cli("marker", *args, "docProps/core.xml")["matches"],
            ["docProps/core.xml"],
        )
        self.cli("marker", *args, "word/document.xml", error="expected marker present")
        self.cli(
            "marker",
            "absent",
            MARKER,
            self.document,
            "--part",
            "word/document.xml",
            error="Scan all parts",
        )

    def test_marker_in_one_and_two_embedded_packages(self):
        leaf = "xl/worksheets/sheet1.xml"
        workbook = package([("xl/workbook.xml", "<book/>"), (leaf, f"<t>{MARKER}</t>")])
        attachment = "xl/embeddings/payload.bin"
        for embedded, location in (
            (workbook, leaf),
            (
                package([("xl/workbook.xml", "<book/>"), (attachment, workbook)]),
                attachment + "!/" + leaf,
            ),
        ):
            with self.subTest(location=location):
                part = "word/embeddings/workbook.xlsx"
                self.document.write_bytes(
                    package([("word/document.xml", "<doc/>"), (part, embedded)])
                )
                expected = part + "!/" + location
                self.assertIn(
                    expected,
                    self.cli("marker", "present", MARKER, self.document)["matches"],
                )
                self.cli("marker", "absent", MARKER, self.document, error=expected)
                self.assertEqual(
                    self.cli("marker", "absent", "separate-control", self.document)[
                        "matches"
                    ],
                    [],
                )

    def test_office_normalized_text_runs_inside_embedding(self):
        member = "xl/sharedStrings.xml"
        embedded = package(
            [(member, "<text><t>fixture</t><t>&#8203;marker</t></text>")]
        )
        self.document.write_bytes(
            package([("word/document.xml", "<doc/>"), ("object.bin", embedded)])
        )
        self.assertEqual(
            HARNESS["marker_locations"](self.document, "fixturemarker", variants=True),
            ["object.bin!/" + member],
        )

    def test_depth_limit_and_unreadable_embedded_archive_fail_absence(self):
        embedded = package([("control.txt", "clean")])
        for _ in range(2):
            embedded = package([("child.zip", embedded)])
        for payload, reason in (
            (embedded, "nesting limit"),
            (b"unreadable", "not a zip file"),
        ):
            with self.subTest(reason=reason):
                self.document.write_bytes(
                    package([("word/document.xml", "<doc/>"), ("child.zip", payload)])
                )
                self.cli("marker", "absent", MARKER, self.document, error=reason)

    def test_archive_limits_count_sibling_packages_together(self):
        leaf = b"small synthetic input"
        embedded = package([("control.txt", leaf)])
        raw = package(
            [("word/document.xml", "<doc/>"), ("a.zip", embedded), ("b.zip", embedded)]
        )
        self.document.write_bytes(raw)
        expanded = len(b"<doc/>") + 2 * (len(embedded) + len(leaf))
        limits = {
            "MAX_ARCHIVE_BYTES": len(raw),
            "MAX_EXPANDED_BYTES": expanded,
            "MAX_ARCHIVE_MEMBERS": 5,
        }
        find = HARNESS["EVIDENCE"]["marker_locations"]
        with patch.dict(find.__globals__, limits):
            self.assertEqual(find(self.document, MARKER, None), [])
            for name, maximum in limits.items():
                with (
                    self.subTest(name=name),
                    patch.dict(find.__globals__, {name: maximum - 1}),
                    self.assertRaisesRegex(ValueError, "limit|budget"),
                ):
                    find(self.document, MARKER, None)


if __name__ == "__main__":
    unittest.main()
