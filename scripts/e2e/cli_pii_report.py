"""Write report.md for one cli-pii-roundtrip run (task 261126_021, NAT-07).

Compares, per chat turn, the text the CLI received (tap stdin), the text it returned
(tap stdout), what the app streamed to the browser and what SQLite saved.

Usage (from backend/): uv run python ../scripts/e2e/cli_pii_report.py <run dir>
"""

import json
import re
import sqlite3
import sys
from pathlib import Path

from app.services.protected_runtime.privacy import TOKEN, token_shaped

ORIGINALS = ["김하늘", "한빛상사", "010-0000-0001", "haneul@example.com"]
# Anything bracketed that looks like an attempt at a token, including altered ones.
LOOSE = re.compile(
    r"\[[^\[\]\n]{1,40}#[^\[\]\n]{0,20}\]|\[[A-Z]{1,13}\s?[0-9]{1,6}[^\]\n]{0,16}\]"
)


def chat_calls(tap: Path) -> list[dict]:
    calls = []
    for call in sorted(tap.iterdir()):
        args = (
            (call / "args").read_text().split("\n") if (call / "args").exists() else []
        )
        stdin = (
            (call / "stdin").read_text(errors="replace")
            if (call / "stdin").exists()
            else ""
        )
        stdout = (
            (call / "stdout").read_text(errors="replace")
            if (call / "stdout").exists()
            else ""
        )
        exit_code = (
            (call / "exit").read_text().strip()
            if (call / "exit").exists()
            else "killed"
        )
        engine = call.name.rsplit("-", 1)[-1]
        sent = answer = None
        if engine == "claude" and "--print" in args:
            sent, answer = stdin, ""
            for line in stdout.splitlines():
                try:
                    frame = json.loads(line)
                except ValueError:
                    continue
                if frame.get("type") == "result" and isinstance(
                    frame.get("result"), str
                ):
                    answer = frame["result"]
        elif engine == "codex" and '"turn/start"' in stdin:
            for line in stdin.splitlines():
                frame = json.loads(line)
                if frame.get("method") == "turn/start":
                    sent = frame["params"]["input"][0]["text"]
            parts = []
            for line in stdout.splitlines():
                try:
                    frame = json.loads(line)
                except ValueError:
                    continue
                if frame.get("method") == "item/agentMessage/delta":
                    parts.append(frame["params"]["delta"])
            answer = "".join(parts)
        if sent is not None:
            calls.append(
                {
                    "engine": engine,
                    "dir": call.name,
                    "sent": sent,
                    "answer": answer,
                    "exit": exit_code,
                }
            )
    return calls


def judge(call: dict, result: dict | None, stored: str | None) -> dict:
    sent, answer = call["sent"], call["answer"] or ""
    sent_tokens = set(TOKEN.findall(sent))
    returned = TOKEN.findall(answer)
    intact = [t for t in returned if t in sent_tokens]
    foreign = [t for t in returned if t not in sent_tokens]
    altered = list(LOOSE.findall(TOKEN.sub("", answer)))
    shown = (result or {}).get("shown", "")
    terminal = (result or {}).get("terminal")
    step1 = not any(value in sent for value in ORIGINALS) and bool(sent_tokens)
    step2 = (
        bool(answer)
        and not foreign
        and not altered
        and not token_shaped(TOKEN.sub("", answer))
    )
    if terminal == "done":
        step3 = (
            not TOKEN.search(shown)
            and not token_shaped(shown)
            and stored == shown
            and not (result or {}).get("page_token_shapes")
        )
    else:
        # A refused answer must not be saved.
        step3 = stored is None
    return {
        "sent_tokens": sorted(sent_tokens),
        "leaked": [value for value in ORIGINALS if value in sent],
        "intact": len(intact),
        "dropped": sorted(sent_tokens - set(returned)),
        "foreign": foreign,
        "altered": altered,
        "restored": [value for value in ORIGINALS if value in shown],
        "step1": step1,
        "step2": step2,
        "step3": step3,
    }


def cell(text: str | None, limit: int = 220) -> str:
    text = (text or "").replace("|", "\\|").replace("\n", "<br>")
    return text if len(text) <= limit else text[:limit] + "…"


def main(run: Path) -> int:
    calls = chat_calls(run / "tap")
    db = sqlite3.connect(run / "data" / "pooka.sqlite3")
    stored_rows = db.execute(
        "SELECT engine, prompt, answer FROM cli_turns ORDER BY rowid"
    ).fetchall()
    lines = [f"# NAT-07 CLI 가명처리 왕복 · {run.name}", ""]
    versions = run / "versions.txt"
    if versions.exists():
        lines += ["```", versions.read_text().strip(), "```", ""]
    lines += [
        "| 엔진 | 턴 | 결과 | 1 가명 입력 | 2 CLI 왕복 | 3 복원·저장 | 토큰 원형/누락/변형 | S3 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    details = []
    failures = 0
    for engine in ("claude", "codex"):
        path = run / f"results-{engine}.json"
        results = json.loads(path.read_text()) if path.exists() else []
        engine_calls = [c for c in calls if c["engine"] == engine]
        engine_rows = [row for row in stored_rows if row[0] == engine]
        for index, result in enumerate(results):
            call = engine_calls[index] if index < len(engine_calls) else None
            stored = next(
                (row[2] for row in engine_rows if row[1] == result["input"]), None
            )
            if call is None:
                lines.append(
                    f"| {engine} | {result['turn']} | {result.get('terminal')} | CLI 호출 없음 | | | | |"
                )
                failures += 1
                continue
            verdict = judge(call, result, stored)
            # Step 2 is an observation: a refused, altered answer is the expected safe outcome.
            failures += not (verdict["step1"] and verdict["step3"])
            mark = lambda ok: "✅" if ok else "❌"
            lines.append(
                f"| {engine} | {result['turn']} | {result.get('terminal')} | {mark(verdict['step1'])} "
                f"| {mark(verdict['step2'])} | {mark(verdict['step3'])} "
                f"| {verdict['intact']}/{len(verdict['dropped'])}/{len(verdict['altered']) + len(verdict['foreign'])} "
                f"| {'✅' if result['session_screenshot'] else '—'} |"
            )
            details += [
                f"## {engine} {result['turn']}",
                "",
                "| | 내용 |",
                "| --- | --- |",
                f"| 입력 | {cell(result['input'])} |",
                f"| CLI가 받은 입력 | {cell(call['sent'])} |",
                f"| CLI 응답 (가명) | {cell(call['answer'])} |",
                f"| 앱 이력 응답 (복원) | {cell(result['shown'] or result['error'])} |",
                f"| SQLite 저장 | {cell(stored) if stored is not None else '저장 없음'} |",
                f"| 원래 값 노출 (입력) | {', '.join(verdict['leaked']) or '없음'} |",
                f"| 누락 토큰 | {', '.join(verdict['dropped']) or '없음'} |",
                f"| 변형·외부 토큰 | {', '.join(verdict['altered'] + verdict['foreign']) or '없음'} |",
                f"| tap | `tap/{call['dir']}` (exit {call['exit']}) |",
                "",
            ]
    lines += [
        "",
        "판정: 1·3단계는 필수, 2단계는 관찰(거절된 변형 응답은 저장 0건이면 안전). 3단계는 앱 이력 API의 복원 응답, SQLite 저장값, 화면 전체 텍스트의 토큰 표기 0건을 함께 본다.",
        "",
    ]
    report = "\n".join(lines + details)
    (run / "report.md").write_text(report)
    print(report.split("\n## ")[0])
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
