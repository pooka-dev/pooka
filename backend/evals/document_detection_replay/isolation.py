"""Seatbelt network policy for the synthetic macOS replay."""

import ctypes
import os
import platform
from collections.abc import Sequence
from pathlib import Path

SANDBOX_EXEC = Path("/usr/bin/sandbox-exec")
SEATBELT_STATUS_PREFIX = "POOKA_REPLAY_SEATBELT "
MACH_SERVICES = (
    "com.apple.dnssd.service",
    "com.apple.nsurlsessiond",
    "com.apple.coreservices.launchservicesd",
    "com.apple.networkd",
)
NETWORK_PROFILE = """(version 1)
(allow default)
(deny network*)
(allow network-bind network-inbound
    (require-all (local tcp "localhost:*") (socket-domain AF_INET)))
(allow network-outbound
    (require-all (remote tcp "localhost:{port}") (socket-domain AF_INET)))
(deny mach-lookup {mach_services})
"""


def seatbelt_command(port: int, command: Sequence[str]) -> list[str]:
    if platform.system() != "Darwin" or platform.machine() != "arm64" or not SANDBOX_EXEC.is_file():
        raise RuntimeError("The kernel-isolated replay requires sandbox-exec on macOS arm64")
    if not 1 <= port <= 65535:
        raise ValueError("Seatbelt requires the bound receiver port")
    mach_services = " ".join(f'(global-name "{name}")' for name in MACH_SERVICES)
    profile = NETWORK_PROFILE.format(port=port, mach_services=mach_services)
    return [str(SANDBOX_EXEC), "-p", profile, *command]


def seatbelt_status() -> dict[str, int]:
    # Darwin sandbox_check filter values. NO_REPORT queries policy without invoking the service.
    no_report = 0x40000000
    global_name = 2
    check = ctypes.CDLL(None).sandbox_check
    check.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int)
    check.restype = ctypes.c_int
    pid = os.getpid()
    return {"network-outbound": check(pid, b"network-outbound", no_report)} | {
        name: check(
            pid, b"mach-lookup", no_report | global_name, ctypes.c_char_p(name.encode("ascii"))
        )
        for name in MACH_SERVICES
    }
