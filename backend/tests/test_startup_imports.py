"""Startup import hygiene regression test.

Importing `app.main` in default desktop mode (`AI_MODEL=cli`) must stay lean and never load
unused API-provider SDKs, demo agent/A2UI frameworks, Alembic, Pillow or ML libraries.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

FORBIDDEN_STARTUP_MODULES = (
    "anthropic",
    "openai",
    "google.genai",
    "pydantic_ai",
    "pydantic_ai_harness",
    "pydantic_ai_skills",
    "a2ui",
    "alembic",
    "numpy",
    "onnxruntime",
    "tokenizers",
    "PIL",
)


def test_desktop_startup_does_not_eagerly_import_heavy_modules(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "AI_MODEL": "cli",
        "ENVIRONMENT": "local",
        "SQLITE_DB_PATH": str(tmp_path / "startup.sqlite3"),
        "MEDIA_DIR": str(tmp_path / "media"),
    }
    probe = (
        "import json, sys; "
        "import app.main; "
        f"forbidden = {FORBIDDEN_STARTUP_MODULES!r}; "
        "loaded = [m for m in forbidden if m in sys.modules or "
        "any(k.startswith(m + '.') for k in sys.modules)]; "
        "print(json.dumps(loaded))"
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", probe],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    loaded = json.loads(result.stdout.strip().splitlines()[-1])
    assert loaded == [], f"Heavy modules eagerly imported at startup: {loaded}"
