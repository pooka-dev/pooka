"""Capture isolated native runtime and network observations for 002."""

import argparse
import json
import os
import platform
import re
import subprocess
from ipaddress import ip_address
from pathlib import Path

SEATBELT = """
(version 1)
(allow default)
(deny file-read* file-write* (subpath (param "USER_LIBRARY")))
"""
LOOPBACK = """
(deny network*)
(allow network-bind network-inbound
    (require-all (local tcp "localhost:*") (socket-domain AF_INET)))
(allow network-outbound
    (require-all (remote tcp "localhost:*") (socket-domain AF_INET)))
(deny mach-lookup
    (global-name "com.apple.dnssd.service")
    (global-name "com.apple.nsurlsessiond")
    (global-name "com.apple.coreservices.launchservicesd")
    (global-name "com.apple.networkd"))
"""
WINDOWS_NETWORK = r"""
$ErrorActionPreference = 'Stop'
$ip = @(Get-NetIPInterface -PolicyStore ActiveStore -IncludeAllCompartments)
$connected = @(Get-NetIPInterface -PolicyStore ActiveStore -IncludeAllCompartments -ConnectionState Connected |
  Select-Object -ExpandProperty InterfaceIndex)
$interfaces = @($ip | Group-Object InterfaceIndex | ForEach-Object {
  $index = [int]$_.Name
  @{name="if-$index"; active=($connected -contains $index); loopback=($index -eq 1)}
})
$routes = @(Get-NetRoute -PolicyStore ActiveStore -IncludeAllCompartments |
  Where-Object { $_.DestinationPrefix -in @('0.0.0.0/0','::/0') })
@{interfaces=$interfaces; defaultRoutePresent=($routes.Count -gt 0)} | ConvertTo-Json -Depth 4 -Compress
"""


def app_command(node, script, evidence, seatbelt_loopback):
    command = [node, str(script)]
    if seatbelt_loopback:
        import pwd

        home = Path(pwd.getpwuid(os.getuid()).pw_dir)
        policy = evidence / "seatbelt.sb"
        policy.write_text(SEATBELT + LOOPBACK, encoding="utf-8")
        command = [
            "/usr/bin/sandbox-exec",
            "-D",
            f"USER_LIBRARY={home / 'Library'}",
            "-f",
            str(policy),
            *command,
        ]
    return command


def non_local_address(value):
    address = ip_address(value.split("%", 1)[0])
    address = getattr(address, "ipv4_mapped", None) or address
    return not (address.is_link_local or address.is_loopback or address.is_unspecified)


def mac_network(interfaces, routes):
    blocks = list(
        re.finditer(
            r"^([A-Za-z][A-Za-z0-9_-]*):\s+flags=[\da-fA-F]+<([^>]+)>",
            interfaces,
            re.MULTILINE,
        )
    )
    rows = []
    for index, match in enumerate(blocks):
        end = blocks[index + 1].start() if index + 1 < len(blocks) else len(interfaces)
        body = interfaces[match.end() : end]
        flags = set(match[2].split(","))
        state = re.search(r"^\s+status:\s+(active|inactive)\b", body, re.MULTILINE)
        addresses = re.findall(r"^[ \t]+inet6?[ \t]+(\S+)", body, re.MULTILINE)
        loopback = "LOOPBACK" in flags
        rows.append(
            {
                "name": match[1],
                "loopback": loopback,
                "active": not loopback
                and "UP" in flags
                and (not state or state[1] == "active")
                and any(non_local_address(address) for address in addresses),
            }
        )
    if not rows or "Routing tables" not in routes:
        raise ValueError("Network inventory could not be read")
    gateways = re.findall(
        r"^[ \t]*(?:default|0\.0\.0\.0/0|::/0)[ \t]+(\S+)", routes, re.MULTILINE
    )
    return {
        "interfaces": rows,
        "defaultRoutePresent": any(
            non_local_address(gateway)
            for gateway in gateways
            if not re.fullmatch(r"link#\d+", gateway)
        ),
    }


def public_network(data):
    rows = []
    for item in data["interfaces"]:
        name = item["name"]
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name) or any(
            type(item[key]) is not bool for key in ("loopback", "active")
        ):
            raise ValueError("Invalid network inventory")
        rows.append(
            {"name": name, "loopback": item["loopback"], "active": item["active"]}
        )
    route = data["defaultRoutePresent"]
    if not rows or type(route) is not bool:
        raise ValueError("Invalid network inventory")
    return {
        "interfaces": rows,
        "defaultRoutePresent": route,
        "activeNonLoopback": any(
            item["active"] and not item["loopback"] for item in rows
        ),
    }


def network_gate(network):
    if not network:
        return "Network snapshots are incomplete"
    snapshots = [network.get(phase, {}) for phase in ("before", "after")]
    if not all(item.get("available") for item in snapshots):
        return "Network snapshots are incomplete"
    if network["policy"] == "operator-network" and any(
        item.get("activeNonLoopback") is not False
        or item.get("defaultRoutePresent") is not False
        for item in snapshots
    ):
        return "Network unverified: active non-loopback interface or default route"
    return None


def network_snapshot(output, phase):
    def query(*args):
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=20,
            check=True,
        ).stdout

    name = f"network-{phase}.txt"
    observed = {"file": name, "available": False}
    try:
        if platform.system() == "Darwin":
            data = mac_network(
                query("/sbin/ifconfig", "-a"), query("/usr/sbin/netstat", "-rn")
            )
        elif platform.system() == "Windows":
            data = json.loads(
                query(
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    WINDOWS_NETWORK,
                )
            )
        else:
            raise ValueError("No host inventory command")
        observed.update(public_network(data), available=True)
    except (OSError, subprocess.SubprocessError, TypeError, KeyError, ValueError):
        pass
    (output / name).write_text(json.dumps(observed, indent=2) + "\n", encoding="utf-8")
    return observed


def storage_contents(home, stores):
    files = []
    process_info = []
    for store in stores:
        root = home / store
        if root.is_symlink() or not root.is_dir():
            continue
        for directory, _, filenames in os.walk(root):
            for name in filenames:
                path = Path(directory) / name
                if path.is_symlink() or not path.is_file():
                    continue
                relative = path.relative_to(home).as_posix()
                files.append(relative)
                if (
                    path.stat().st_size <= 8 * 1024**2
                    and b"ProcessInfo" in path.read_bytes()
                ):
                    process_info.append(relative)
    return {
        "files": sorted(files),
        "deviceIdPresent": any(
            Path(name).stem.casefold() == "deviceid" for name in files
        ),
        "processInfoFiles": sorted(process_info),
    }


def main():
    parser = argparse.ArgumentParser(
        description="Check the host network before Office acceptance"
    )
    parser.add_argument(
        "output", type=Path, help="New directory for the redacted preflight snapshot"
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    snapshot = network_snapshot(args.output, "preflight")
    issue = network_gate(
        {"policy": "operator-network", "before": snapshot, "after": snapshot}
    )
    print(issue or "Network preflight passed")
    return int(issue is not None)


if __name__ == "__main__":
    raise SystemExit(main())
