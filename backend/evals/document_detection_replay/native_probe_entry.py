"""Socket calls executed by the bundled replay interpreter."""

import ctypes
import json
import socket
import struct
import sys


def probe_socket(host: str, port: int, *, datagram: bool, native: bool) -> int | str:
    family = socket.AF_INET6 if host == "::1" else socket.AF_INET
    ip = socket.inet_pton(family, host)
    if host == "0.0.0.0":
        raise ValueError("Wildcard is only used for the bind control")
    if host not in {"127.0.0.1", "::1"}:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as local:
            local.bind((host, 0))
    kind = socket.SOCK_DGRAM if datagram else socket.SOCK_STREAM
    with socket.socket(family, kind) as client:
        if not native:
            try:
                if datagram:
                    client.sendto(b"\0", (host, port))
                else:
                    client.connect((host, port))
            except PermissionError as exc:
                return "audit_denied" if exc.errno is None else exc.errno
            return 0

        libc = ctypes.CDLL(None, use_errno=True)
        # Darwin sockaddr starts with a length byte followed by the address family.
        address = (
            struct.pack("!BBH4s8x", 16, family, port, ip)
            if family == socket.AF_INET
            else struct.pack("!BBHI16sI", 28, family, port, 0, ip, 0)
        )
        address_args = (client.fileno(), address, ctypes.c_uint32(len(address)))
        if datagram:
            libc.sendto.restype = ctypes.c_ssize_t
            result = libc.sendto(client.fileno(), b"\0", ctypes.c_size_t(1), 0, *address_args[1:])
        else:
            result = libc.connect(*address_args)
        return ctypes.get_errno() if result == -1 else 0


def wildcard_bind(*, native: bool) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
        if not native:
            client.bind(("0.0.0.0", 0))
            return 0
        libc = ctypes.CDLL(None, use_errno=True)
        address = struct.pack("!BBH4s8x", 16, socket.AF_INET, 0, b"\0" * 4)
        result = libc.bind(client.fileno(), address, ctypes.c_uint32(len(address)))
        return ctypes.get_errno() if result == -1 else 0


def probe_main() -> None:
    mode, allowed, unapproved, interface = sys.argv[1:]
    allowed_port, unapproved_port = int(allowed), int(unapproved)
    native = mode == "native"
    results = {
        "allowed_tcp4": probe_socket("127.0.0.1", allowed_port, datagram=False, native=native),
        "other_tcp4_port": probe_socket(
            "127.0.0.1", unapproved_port, datagram=False, native=native
        ),
        "same_port_tcp6": probe_socket("::1", allowed_port, datagram=False, native=native),
        "same_port_udp4": probe_socket("127.0.0.1", allowed_port, datagram=True, native=native),
        "wildcard_tcp4_bind": wildcard_bind(native=native),
    }
    if interface:
        results["same_port_interface_tcp4"] = probe_socket(
            interface, allowed_port, datagram=False, native=native
        )
    print(json.dumps(results))


if __name__ == "__main__":
    probe_main()
