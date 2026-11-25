from pathlib import Path

from app.services.protected_runtime import executables


def test_finder_finds_latest_native_codex_extension_and_prefers_path(monkeypatch, tmp_path):
    monkeypatch.setattr(executables.sys, "platform", "darwin")
    monkeypatch.setattr(executables.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(executables.shutil, "which", lambda _: None)
    monkeypatch.setattr(executables.os, "access", lambda p, _: p.is_relative_to(tmp_path))
    extensions = tmp_path / ".vscode/extensions"

    def install(name):
        binary = extensions / name / "bin/macos-aarch64/codex"
        binary.parent.mkdir(parents=True)
        binary.touch()
        return str(binary)

    install("openai.chatgpt-26.9.1-darwin-arm64")
    newest = install("openai.chatgpt-26.11.1-darwin-arm64")
    install("openai.chatgpt-99.99.9-darwin-x64")
    assert executables.resolve_cli("codex") == newest
    assert executables.resolve_cli("claude") is None
    monkeypatch.setattr(executables.shutil, "which", lambda name: f"/bin/{name}")
    assert executables.resolve_cli("codex") == "/bin/codex"
