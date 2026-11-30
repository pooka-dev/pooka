"""Launch an unmodified packaged sidecar against the replay's sole HTTPS peer."""

import json
import os
import runpy
import sys
from pathlib import Path

import anyio
import certifi


def main() -> None:
    sidecar, port_text, trust_root, officecli, claude, *entrypoint_args = sys.argv[1:]
    if os.environ.pop("POOKA_REPLAY_REQUIRE_SEATBELT", None) == "1":
        policy = runpy.run_path(str(Path(__file__).with_name("isolation.py")))
        status = policy["seatbelt_status"]()
        print(policy["SEATBELT_STATUS_PREFIX"] + json.dumps(status), flush=True)
        if any(result != 1 for result in status.values()):
            raise RuntimeError("Replay sidecar did not observe the required Seatbelt denials")
    peer = ("127.0.0.1", int(port_text))
    connect_tcp = anyio.connect_tcp

    async def connect_loopback(remote_host, remote_port, **kwargs):
        if (remote_host, remote_port) == ("api.openai.com", 443):
            # HTTPCore verifies TLS separately against the app's original HTTPS authority.
            remote_host, remote_port = peer
        if (remote_host, remote_port) != peer:
            raise PermissionError("Only the synthetic HTTPS receiver is available")
        return await connect_tcp(remote_host, remote_port, **kwargs)

    def isolate(event: str, args: tuple) -> None:
        if event == "socket.connect" and args[1] != peer:
            raise PermissionError("Only the synthetic HTTPS receiver is available")
        if event in {"socket.sendto", "socket.sendmsg"}:
            raise PermissionError("Unconnected socket sends are disabled during synthetic replay")
        if event == "socket.getaddrinfo" and args[0] not in (peer[0], peer[0].encode()):
            raise PermissionError("DNS is disabled during synthetic replay")
        if event in {"socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo"}:
            raise PermissionError("DNS is disabled during synthetic replay")
        if event in {
            "os.system",
            "os.exec",
            "os.posix_spawn",
            "os.fork",
            "os.forkpty",
            "pty.spawn",
        }:
            raise PermissionError("Only the allowlisted subprocess launch path is available")
        if event == "subprocess.Popen":
            executable, argv, _, _ = args
            allowed = executable == officecli or (
                executable == "/usr/bin/sandbox-exec"
                and claude != "-"
                and isinstance(argv, (tuple, list))
                and claude in argv
            )
            if not allowed:
                raise PermissionError("Only bundled OfficeCLI and pinned, sandboxed Claude may run")

    certifi.where = lambda: trust_root
    anyio.connect_tcp = connect_loopback
    sys.addaudithook(isolate)
    os.environ.pop("POOKA_BUNDLED_NER_MANIFEST", None)
    sys.argv = [sidecar, *entrypoint_args]
    runpy.run_path(sidecar, run_name="__main__")


if __name__ == "__main__":
    main()
