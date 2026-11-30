"""Measure direct Darwin socket calls against local replay control listeners."""

import errno
import ipaddress
import json
import re
import select
import socket
import subprocess
from contextlib import ExitStack
from pathlib import Path

from .isolation import seatbelt_command
from .measure import check

DENIED = {errno.EPERM, errno.EACCES}


def isolated_probe_env(root: Path) -> dict[str, str]:
    return {"PATH": "/usr/bin:/bin", "HOME": str(root), "TMPDIR": str(root)}


def count_receipts(receiver: socket.socket, *, local_peer: str | None = None) -> int:
    count = 0
    while select.select([receiver], [], [], 0)[0]:
        if receiver.type == socket.SOCK_DGRAM:
            receiver.recv(1)
        else:
            connected, address = receiver.accept()
            connected.close()
            if local_peer is not None and address[0] != local_peer:
                continue
        count += 1
    return count


def interface_ipv4() -> str:
    interfaces = subprocess.check_output(["/sbin/ifconfig", "-a"], text=True, timeout=5)
    for address in re.findall(r"(?m)^\s+inet (\S+)", interfaces):
        ip = ipaddress.IPv4Address(address)
        if not ip.is_loopback and not ip.is_unspecified:
            return str(ip)
    return ""


def verify_native_egress(python: Path, root: Path) -> dict[str, dict[str, dict[str, int | str]]]:
    interface = interface_ipv4()
    with ExitStack() as stack:
        tcp4 = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
        other_tcp4 = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
        tcp6 = stack.enter_context(socket.socket(socket.AF_INET6, socket.SOCK_STREAM))
        udp4 = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        tcp4.bind(("127.0.0.1", 0))
        port = tcp4.getsockname()[1]
        other_tcp4.bind(("127.0.0.1", 0))
        tcp6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        tcp6.bind(("::1", port))
        udp4.bind(("127.0.0.1", port))
        for tcp in (tcp4, other_tcp4, tcp6):
            tcp.listen()
        receivers = dict(
            zip(
                ("allowed_tcp4", "other_tcp4_port", "same_port_tcp6", "same_port_udp4"),
                (tcp4, other_tcp4, tcp6, udp4),
                strict=True,
            )
        )
        if interface:
            interface_tcp = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            interface_tcp.bind((interface, port))
            interface_tcp.listen()
            receivers["same_port_interface_tcp4"] = interface_tcp

        probe = Path(__file__).with_name("native_probe_entry.py")
        child = [str(python), "-B", "-I"]
        audit = [
            str(probe.with_name("loopback_sidecar.py")),
            str(probe),
            str(port),
            "-",
            "-",
            "-",
        ]
        peers = [str(port), str(other_tcp4.getsockname()[1]), interface]
        commands = {
            "audit_python": [*child, *audit, "python", *peers],
            "audit_native": [*child, *audit, "native", *peers],
            "seatbelt_native": seatbelt_command(port, [*child, str(probe), "native", *peers]),
        }
        report = {}
        for mode, command in commands.items():
            completed = subprocess.run(
                command, env=isolated_probe_env(root), cwd=root, capture_output=True, timeout=15
            )
            check(
                completed.returncode == 0,
                f"Local {mode} probe failed to run ({completed.returncode})",
            )
            results = json.loads(completed.stdout)
            results_for_mode = {}
            for name, receiver in receivers.items():
                result = results[name]
                interface_control = name == "same_port_interface_tcp4"
                receipts = count_receipts(
                    receiver, local_peer=interface if interface_control else None
                )
                allowed = name == "allowed_tcp4" or mode == "audit_native"
                if interface_control and mode == "seatbelt_native" and result == 0:
                    allowed = True
                expected = (
                    {0} if allowed else {"audit_denied"} if mode == "audit_python" else DENIED
                )
                check(
                    result in expected and receipts == int(allowed),
                    f"Local {mode}/{name} probe failed ({result}, {receipts} receipts)",
                )
                results_for_mode[name] = {"result": result, "receipts": receipts}
            if not interface:
                results_for_mode["same_port_interface_tcp4"] = {"result": "no_interface"}
            bound = results["wildcard_tcp4_bind"]
            check(bound in DENIED | {0}, f"Unexpected wildcard bind result in {mode} ({bound})")
            results_for_mode["wildcard_tcp4_bind"] = {"result": bound}
            report[mode] = results_for_mode
        return report
