"""Extra Claude Code and Codex accounts on this device, each with its own sign-in folder.

The system default account is whatever the CLI uses without POOKA's help. An added account is
a folder under the app data directory that the CLI uses as ``CLAUDE_CONFIG_DIR`` or
``CODEX_HOME``. The CLI keeps the credentials there (or in the keychain under its own name), so
POOKA never reads tokens. New CLI processes use the active account; processes that are already
running keep the account they started with.
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import shutil
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.exceptions import NotFoundError, ValidationError
from pipeline.runtime import ACCOUNT_VARIABLES, folder_in_use, set_account_home

AccountEngine = Literal["claude", "codex"]
ACCOUNT_ENGINES: tuple[AccountEngine, ...] = ("claude", "codex")
MAX_ACCOUNTS = 8
_LOCK = threading.Lock()


ACCOUNT_ID = r"^[0-9a-f]{16}$"


class RunnerAccount(BaseModel):
    id: str = Field(pattern=ACCOUNT_ID)
    engine: AccountEngine
    label: str = Field(max_length=60)
    created_at: str


class _State(BaseModel):
    accounts: list[RunnerAccount] = Field(default_factory=list)
    active: dict[str, str] = Field(default_factory=dict)
    # Entries this version cannot use are kept as written, so a later save does not drop them.
    unreadable: list[object] = Field(default_factory=list)


def root() -> Path:
    return settings.sqlite_db_path.parent / "runner-accounts"


def home(account: RunnerAccount) -> Path:
    folder = root() / account.engine / account.id
    # Ids come from a local file; a path that leaves the engine folder is never used or deleted.
    if folder.resolve().parent != (root() / account.engine).resolve():
        raise ValidationError(
            message="계정 폴더가 올바르지 않습니다.", details={"engine": account.engine}
        )
    return folder


def _state_path() -> Path:
    return root() / "accounts.json"


def _usable(account: RunnerAccount) -> bool:
    try:
        folder = home(account)
    except ValidationError:
        return False
    return not folder.is_symlink()


def _read() -> _State:
    """Read the saved accounts. Damaged parts fall back to the system default, never an error."""
    path = _state_path()
    try:
        raw = json.loads(path.read_text(encoding="utf8"))
    except FileNotFoundError:
        return _State()
    except (OSError, ValueError):
        _set_aside(path)
        return _State()
    if not isinstance(raw, dict):
        _set_aside(path)
        return _State()
    entries, kept = raw.get("accounts") or [], raw.get("unreadable") or []
    if not isinstance(entries, list) or not isinstance(kept, list):
        _set_aside(path)
        return _State()
    state = _State(unreadable=list(kept))
    for entry in entries:
        try:
            account = RunnerAccount.model_validate(entry)
        except ValueError:
            state.unreadable.append(entry)
            continue
        if _usable(account):
            state.accounts.append(account)
        else:
            state.unreadable.append(entry)
    active = raw.get("active")
    if isinstance(active, dict):
        state.active = {
            k: v for k, v in active.items() if isinstance(k, str) and isinstance(v, str)
        }
    return state


def _set_aside(path: Path) -> None:
    """Keep a file that cannot be parsed next to the new one instead of overwriting it."""
    with contextlib.suppress(OSError):
        path.replace(path.with_name(f"accounts.unreadable-{secrets.token_hex(4)}.json"))


def _private(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder.chmod(0o700)


def _write(state: _State) -> None:
    folder = root()
    _private(folder)
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".accounts-", suffix=".json")
    try:
        with os.fdopen(handle, "w", encoding="utf8") as stream:
            stream.write(state.model_dump_json(indent=2))
        os.replace(temporary, _state_path())
    finally:
        Path(temporary).unlink(missing_ok=True)


def _check_engine(engine: str) -> AccountEngine:
    if engine not in ACCOUNT_ENGINES:
        raise ValidationError(
            message="이 실행기는 계정을 추가할 수 없습니다.", details={"engine": engine}
        )
    return engine  # type: ignore[return-value]


def apply_active() -> None:
    """Point new CLI processes at the saved active accounts. Missing folders fall back."""
    with _LOCK:
        state = _read()
    for engine in ACCOUNT_ENGINES:
        chosen = next(
            (a for a in state.accounts if a.engine == engine and a.id == state.active.get(engine)),
            None,
        )
        folder = home(chosen) if chosen else None
        usable = folder is not None and folder.is_dir() and not folder.is_symlink()
        set_account_home(engine, str(folder) if usable else None)


def accounts(engine: str) -> tuple[list[RunnerAccount], str | None]:
    engine = _check_engine(engine)
    with _LOCK:
        state = _read()
    listed = [a for a in state.accounts if a.engine == engine]
    active = state.active.get(engine)
    return listed, active if any(a.id == active for a in listed) else None


def get(engine: str, account_id: str) -> RunnerAccount:
    listed, _ = accounts(engine)
    for account in listed:
        if account.id == account_id:
            return account
    raise NotFoundError(message="계정을 찾을 수 없습니다.", details={"engine": engine})


def add(engine: str, label: str | None = None) -> RunnerAccount:
    engine = _check_engine(engine)
    with _LOCK:
        state = _read()
        mine = [a for a in state.accounts if a.engine == engine]
        if len(mine) >= MAX_ACCOUNTS:
            raise ValidationError(
                message=f"계정은 실행기마다 {MAX_ACCOUNTS}개까지 추가할 수 있습니다.",
                details={"engine": engine},
            )
        account = RunnerAccount(
            id=secrets.token_hex(8),
            engine=engine,
            label=(label or "").strip()[:60] or f"계정 {len(mine) + 1}",
            created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        _private(root())
        _private(root() / engine)
        home(account).mkdir(mode=0o700)
        state.accounts.append(account)
        _write(state)
    return account


def activate(engine: str, account_id: str | None) -> None:
    engine = _check_engine(engine)
    with _LOCK:
        state = _read()
        if account_id is None:
            state.active.pop(engine, None)
        else:
            if not any(a.engine == engine and a.id == account_id for a in state.accounts):
                raise NotFoundError(message="계정을 찾을 수 없습니다.", details={"engine": engine})
            state.active[engine] = account_id
        _write(state)
    apply_active()


def in_use(account: RunnerAccount) -> bool:
    """Whether a CLI run started by this app still uses this account's folder."""
    return folder_in_use(str(home(account)))


def ensure_removable(engine: str, account_id: str) -> RunnerAccount:
    account = get(engine, account_id)
    if in_use(account):
        raise ValidationError(
            message="이 계정으로 실행 중인 작업이 있습니다. 작업이 끝난 뒤 지우세요.",
            details={"engine": engine},
        )
    return account


def remove(engine: str, account_id: str) -> None:
    """Forget an added account and delete its folder. The system default is never touched."""
    account = ensure_removable(engine, account_id)
    with _LOCK:
        state = _read()
        state.accounts = [a for a in state.accounts if a.id != account.id]
        if state.active.get(engine) == account.id:
            state.active.pop(engine, None)
        _write(state)
    shutil.rmtree(home(account), ignore_errors=True)
    apply_active()


def homes(engine: str) -> list[Path]:
    """Every folder this CLI may keep state in: the system default and each added account."""
    variable = ACCOUNT_VARIABLES[_check_engine(engine)]
    default_folder = {"claude": ".claude", "codex": ".codex"}[engine]
    system = os.environ.get(variable)
    folders = [Path(system) if system else Path.home() / default_folder]
    listed, _ = accounts(engine)
    folders.extend(home(account) for account in listed)
    return folders
