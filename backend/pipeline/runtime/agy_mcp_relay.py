"""Stdio MCP server that Antigravity CLI starts for one POOKA run.

It only relays lines between Antigravity CLI and the run's loopback listener; the backend answers
every MCP message. Standard library only: it runs with `python -I` and the run's two variables.
"""

import os
import socket
import sys
import threading

_LINE_LIMIT = 1024 * 1024


def _upstream(connection: socket.socket) -> None:
    try:
        while line := sys.stdin.buffer.readline(_LINE_LIMIT + 1):
            if len(line) > _LINE_LIMIT:
                break
            connection.sendall(line)
    except OSError:
        pass
    os._exit(0)


def main() -> None:
    port = int(os.environ["POOKA_AGY_RELAY_PORT"])
    secret = os.environ["POOKA_AGY_RELAY_SECRET"]
    connection = socket.create_connection(("127.0.0.1", port), timeout=10)
    connection.settimeout(None)
    connection.sendall(secret.encode() + b"\n")
    threading.Thread(target=_upstream, args=(connection,), daemon=True).start()
    replies = connection.makefile("rb")
    try:
        while line := replies.readline(_LINE_LIMIT + 1):
            if len(line) > _LINE_LIMIT:
                break
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
    except OSError:
        pass
    os._exit(0)


if __name__ == "__main__":
    main()
