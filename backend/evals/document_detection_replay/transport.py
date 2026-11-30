"""Temporary profile and TLS receiver for the packaged document replay."""

import hashlib
import http.client
import json
import os
import re
import secrets
import select
import shlex
import shutil
import ssl
import subprocess
import threading
import time
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

from .isolation import MACH_SERVICES, SANDBOX_EXEC, SEATBELT_STATUS_PREFIX, seatbelt_command
from .measure import TOKEN, check
from .native_probe import isolated_probe_env

PATH = "/v1/chat/completions"
MANAGED_AUTHORITY = "api.openai.com"
CLAUDE_SHA256 = "f3d8129ec7ddaf158c10e193df546421499d69b7f44ec2f0b67c3fe54f601cb9"
MAX_BODY = 1_048_576


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def projection(body):
    return json.loads(json.loads(body)["messages"][1]["content"])


@dataclass
class Receipt:
    destination: str
    body: bytes


class Receiver(ThreadingHTTPServer):
    def __init__(self, context):
        super().__init__(("127.0.0.1", 0), SyntheticCompletion)
        self.context = context
        self.receipts = []
        self.errors = []
        self.connections = 0
        self.confirmed = 0

    @property
    def authority(self):
        return f"127.0.0.1:{self.server_port}"

    def destination(self, engine):
        authority = self.authority if engine == "company" else MANAGED_AUTHORITY
        return "https://" + authority + PATH

    def get_request(self):
        connection, address = super().get_request()
        self.connections += 1
        try:
            connection.settimeout(5)
            return self.context.wrap_socket(connection, server_side=True), address
        except OSError:
            connection.close()
            raise

    def handle_error(self, request, client_address):
        self.errors.append("receiver handler failed")


class SyntheticCompletion(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_POST(self):
        server = self.server
        try:
            host = self.headers["Host"]
            check(host in {server.authority, MANAGED_AUTHORITY}, "invalid receiver authority")
            check(self.path == PATH, "invalid receiver path")
            check(self.headers["Content-Type"] == "application/json", "invalid receiver media")
            length = int(self.headers["Content-Length"])
            check(0 < length <= MAX_BODY, "invalid receiver body length")
            body = self.rfile.read(length)
            check(len(body) == length, "incomplete receiver body")
            server.receipts.append(Receipt(f"https://{host}{self.path}", body))
            data = projection(body)
            numeric = data["evidence"][0]
            value = numeric["text"]
            check(value == "16000" or re.fullmatch(TOKEN, value), "numeric evidence missing")
            proposal = {
                "schema_version": 1,
                "changes": [
                    {
                        "op": "set_cell_value",
                        "target_ref": data["targets"][0]["target_ref"],
                        "value": (
                            16000
                            if value == "16000"
                            else {"kind": "token", "token": value, "as_type": "number"}
                        ),
                        "evidence_refs": [numeric["evidence_ref"]],
                    }
                ],
            }
            response = {
                "choices": [{"message": {"content": json.dumps(proposal)}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        except Exception:
            server.errors.append("synthetic completion rejected")
            self.send_error(400)
            return
        payload = json.dumps(response).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@contextmanager
def serving(root):
    cert, key = root / "loopback.pem", root / "loopback-key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            f"subjectAltName=IP:127.0.0.1,DNS:{MANAGED_AUTHORITY}",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    with Receiver(context) as receiver:
        thread = threading.Thread(target=receiver.serve_forever, daemon=True)
        thread.start()
        try:
            yield receiver, cert
        finally:
            receiver.shutdown()
            thread.join()


class API:
    def __init__(self, ready, guard):
        self.port = ready["port"]
        self.headers = {
            "Authorization": f"Bearer {ready['access']}",
            "X-Agent-Kit-Session": guard,
        }

    def request(self, path, method="GET", *, data=None, upload=None):
        headers = self.headers.copy()
        body = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(data).encode()
        if upload:
            name, media_type, content = upload
            boundary = uuid4().hex
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
            body = (
                (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                    f"Content-Type: {media_type}\r\n\r\n"
                ).encode()
                + content
                + f"\r\n--{boundary}--\r\n".encode()
            )
        client = http.client.HTTPConnection("127.0.0.1", self.port, timeout=120)
        try:
            client.request(method, "/api/v1" + path, body, headers)
            response = client.getresponse()
            reply = response.read()
            if "json" in response.getheader("Content-Type", ""):
                reply = json.loads(reply)
            return response.status, reply
        finally:
            client.close()

    def expect(self, status, path, method="GET", **kwargs):
        actual, reply = self.request(path, method, **kwargs)
        if actual != status:
            code = reply.get("error", {}).get("code") if isinstance(reply, dict) else None
            raise RuntimeError(
                f"{method} {path.rsplit('/', 1)[-1]}: HTTP {actual} ({code}), expected {status}"
            )
        return reply


def wait_ready(process):
    seatbelt = None
    expected_status = dict.fromkeys(("network-outbound", *MACH_SERVICES), 1)
    status_prefix = SEATBELT_STATUS_PREFIX.encode("ascii")
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        ready, _, _ = select.select([process.stdout], [], [], deadline - time.monotonic())
        if not ready:
            break
        line = process.stdout.readline()
        if not line:
            raise RuntimeError(f"packaged sidecar exited before readiness ({process.poll()})")
        if line.startswith(status_prefix):
            seatbelt = json.loads(line.removeprefix(status_prefix))
            check(seatbelt == expected_status, "packaged sidecar Seatbelt check failed")
        if line.startswith(b"AGENTKIT_READY "):
            check(seatbelt == expected_status, "packaged sidecar Seatbelt check is missing")
            return json.loads(line.removeprefix(b"AGENTKIT_READY ")), seatbelt
    raise RuntimeError("packaged sidecar readiness timed out")


def officecli_wrapper(runtime: Path, root: Path, *, exit_log: Path | None = None) -> Path:
    packaged_officecli = runtime / "backend/.bin/officecli"
    check(packaged_officecli.is_file(), "packaged OfficeCLI is missing")
    officecli = root / "officecli"
    command = (
        f"{SANDBOX_EXEC} -p '(version 1) (allow default) (deny network*)' "
        f'{shlex.quote(str(packaged_officecli))} "$@"\n'
    )
    if exit_log is None:
        script = f"exec {command}"
    else:
        exit_log.touch()
        script = (
            command
            + "status=$?\n"
            + f'printf "%s\\n" "$status" >> {shlex.quote(str(exit_log))}\n'
            + 'exit "$status"\n'
        )
    officecli.write_text("#!/bin/sh\n" + script)
    officecli.chmod(0o700)
    return officecli


def probe_officecli(
    runtime: Path, root: Path, receiver_port: int, fixture: Path
) -> dict[str, int | bool]:
    root.mkdir()
    officecli = officecli_wrapper(runtime, root)
    local_fixture = root / fixture.name
    shutil.copyfile(fixture, local_fixture)
    env = isolated_probe_env(root) | {
        "OFFICECLI_STATE_DIR": str(root / "state"),
        "OFFICECLI_SKIP_UPDATE": "1",
        "OFFICECLI_NO_AUTO_INSTALL": "1",
        "OFFICECLI_NO_AUTO_RESIDENT": "1",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
    }
    command = [str(officecli), "view", local_fixture.name, "text", "--max-lines", "2000"]
    standalone = subprocess.run(command, cwd=root, env=env, capture_output=True, timeout=20)
    check(
        standalone.returncode == 0 and bool(standalone.stdout), "Standalone OfficeCLI probe failed"
    )
    nested = subprocess.run(
        seatbelt_command(receiver_port, command), cwd=root, env=env, capture_output=True, timeout=20
    )
    denied = b"sandbox_apply: Operation not permitted" in nested.stderr
    matches = nested.returncode == 0 and nested.stdout == standalone.stdout
    check(
        matches or (nested.returncode == 71 and denied and not nested.stdout),
        "Unexpected OfficeCLI result under the sidecar policy",
    )
    check(file_hash(local_fixture) == file_hash(fixture), "OfficeCLI changed the input fixture")
    return {
        "standalone_exit": standalone.returncode,
        "nested_exit": nested.returncode,
        "nested_sandbox_apply_denied": denied,
        "nested_text_matches_standalone": matches,
    }


@contextmanager
def sidecar(runtime, root, receiver, cert, profile, claude, diagnostics):
    root.mkdir()
    guard = secrets.token_hex(32)
    backend = runtime / "backend"
    officecli_exits = root / "officecli-exits"
    officecli = officecli_wrapper(runtime, root, exit_log=officecli_exits)
    check(
        not (backend / ".env").exists() and not (runtime / ".env").exists(), "bundle contains .env"
    )
    temp = root / "tmp"
    temp.mkdir()
    path = ["/usr/bin", "/bin"]
    if claude:
        local_bin = root / "bin"
        local_bin.mkdir()
        (local_bin / "claude").symlink_to(claude)
        path.insert(0, str(local_bin))
    env = {
        "PATH": os.pathsep.join(path),
        "HOME": str(root),
        "TMPDIR": str(temp),
        "POOKA_REPLAY_REQUIRE_SEATBELT": "1",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "AGENT_KIT_SESSION": guard,
        "SECRET_KEY": secrets.token_hex(32),
        "API_KEY": secrets.token_hex(21),
        "AI_MODEL": "cli",
        "ENVIRONMENT": "local",
        "PII_MODE": "rules",
        "PII_STRICT": "true",
        "MEDIA_DIR": str(root / "media"),
        "SQLITE_DB_PATH": str(root / "replay.sqlite3"),
        "OFFICE_WORKSPACE_DIR": str(root / "media" / "workspaces"),
        "OFFICECLI_BIN": str(officecli),
        "OPENAI_API_KEY": "synthetic-loopback-key",
        "DOCUMENT_EXTERNAL_MODEL": "gpt-6.2-astra",
        "DOCUMENT_COMPANY_BASE_URL": "https://" + receiver.authority + "/v1",
        "DOCUMENT_COMPANY_MODEL": "synthetic-company",
        "DOCUMENT_LOCAL_BASE_URL": "http://127.0.0.1:1/v1",
        "DOCUMENT_LOCAL_MODEL": "preview-only",
    }
    entrypoint = runtime / "sidecar.py"
    if profile == "rules-only":
        # The same sidecar auto-selects NER only when its adjacent bundle exists.
        entrypoint = root / "sidecar.py"
        shutil.copyfile(runtime / entrypoint.name, entrypoint)
        for name in ("veilkit-bundle.json", "desktop-release.json"):
            (root / name).symlink_to(runtime / name)

    launch = Path(__file__).with_name("loopback_sidecar.py")
    command = [
        str(runtime / "python/bin/python3"),
        "-B",
        "-I",
        str(launch),
        str(entrypoint),
        str(receiver.server_port),
        str(cert),
        str(officecli),
        str(claude or "-"),
    ]
    with subprocess.Popen(
        seatbelt_command(receiver.server_port, command),
        cwd=backend,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    ) as process:
        try:
            ready, seatbelt = wait_ready(process)
            yield API(ready, guard)
            diagnostics[root.name] = {
                "sandbox_check": seatbelt,
                "officecli_exits": dict(Counter(officecli_exits.read_text().splitlines())),
            }
        finally:
            if process.stdin is not None:
                process.stdin.close()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
