"""Start the development-only evaluation HTTP app on loopback."""

from __future__ import annotations

import argparse
import os
import secrets
import tempfile
from pathlib import Path

import uvicorn

from evals.eval_app import create_eval_app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args(argv)
    directory = args.work_dir.resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    token_file = directory / "eval.token"
    with tempfile.NamedTemporaryFile(dir=directory, mode="w", delete=False) as handle:
        pending = Path(handle.name)
        try:
            with handle:
                handle.write(token + "\n")
            os.replace(pending, token_file)
        finally:
            pending.unlink(missing_ok=True)
    uvicorn.run(
        create_eval_app(token, directory), host="127.0.0.1", port=args.port, access_log=False
    )


if __name__ == "__main__":
    main()
