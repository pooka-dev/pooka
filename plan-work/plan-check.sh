#!/bin/sh
# 기획 작업 파일 검사. 체크포인트 형식은 checkpoint.sh가 확인한다.
#   sh plan-work/plan-check.sh [--ready] <plan.md>

ready=0
if [ "${1:-}" = "--ready" ]; then
    ready=1
    shift
fi

if [ "$#" -ne 1 ]; then
    printf '%s\n' '사용법: sh plan-work/plan-check.sh [--ready] <plan.md>' >&2
    exit 2
fi

file=$1
if [ ! -f "$file" ] || [ ! -r "$file" ]; then
    printf '기획 파일을 읽을 수 없습니다: %s\n' "$file" >&2
    exit 1
fi

dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
log="$dir/decisions/decision-log.md"
[ -f "$log" ] || log=/dev/null

name=$(basename -- "$file")
name=${name%.md}

failed=0

if [ "$ready" -eq 1 ]; then
    cp_report=$(sh "$dir/checkpoint.sh" --ready "$file" 2>&1) || failed=1
else
    cp_report=$(sh "$dir/checkpoint.sh" "$file" 2>&1) || failed=1
fi

if report=$(LC_ALL=C awk -v ready="$ready" -v name="$name" -v logfile="$log" '
function fail(message, line_number) {
    if (line_number) printf "줄 %d: %s\n", line_number, message
    else print message
    invalid = 1
}

function uncomment(line, state,    out, marker) {
    out = ""
    while (length(line)) {
        if (state_comment[state]) {
            marker = index(line, "-->")
            if (!marker) return out
            state_comment[state] = 0
            line = substr(line, marker + 3)
        } else {
            marker = index(line, "<!--")
            if (!marker) return out line
            state_comment[state] = 1
            out = out substr(line, 1, marker - 1)
            line = substr(line, marker + 4)
        }
    }
    return out
}

function collect_pd(line, target,    rest, id) {
    rest = line
    while (match(rest, /PD-[0-9][0-9]+/)) {
        id = substr(rest, RSTART, RLENGTH)
        target[id] = 1
        rest = substr(rest, RSTART + RLENGTH)
    }
}

function close_scenario() {
    if (scen_line && !scen_result) fail("시나리오에 `- 결과:` 줄이 필요합니다.", scen_line)
    scen_line = 0
    scen_result = 0
}

function close_requirement() {
    close_scenario()
    if (!req_line) return
    if (!req_scenarios) fail("요구사항에 시나리오(#### 시나리오:)가 하나 이상 필요합니다.", req_line)
    if (req_kind == "변경" && !req_current) fail("[변경] 요구사항에 `- 현재 사양:` 줄이 필요합니다.", req_line)
    if (req_kind == "삭제" && (!req_reason || !req_migration)) fail("[삭제] 요구사항에 `- 이유:`와 `- 전환:` 줄이 필요합니다.", req_line)
    req_line = 0
}

BEGIN {
    required["## 문제와 배경"] = 1
    required["## 대상 사용자"] = 1
    required["## 범위"] = 1
    required["## 사용자 흐름"] = 1
    required["## 수용 기준"] = 1
    required["## 성공 기준"] = 1
    required["## 예외 상황"] = 1
    required["## 근거"] = 1
    required["## 미정 항목"] = 1
    required["## 체크포인트"] = 1
    required["## 변경 기록"] = 1
    required["## 재개 메모"] = 1
    valid_status["pending"] = 1
    valid_status["progress"] = 1
    valid_status["review"] = 1
    valid_status["done"] = 1
    valid_status["drop"] = 1
    valid_type["new"] = 1
    valid_type["change"] = 1

    while ((getline raw < logfile) > 0) {
        sub(/\r$/, "", raw)
        clean = uncomment(raw, "log")
        if (clean ~ /^- PD-[0-9][0-9]+[[:blank:]]+\[(확정|미정)\]/) {
            id = clean
            sub(/^- /, "", id)
            sub(/[[:blank:]].*$/, "", id)
            known[id] = 1
        }
    }
    close(logfile)
}

{
    sub(/\r$/, "")
    if (NR == 1) {
        if ($0 ~ /^---[[:blank:]]*$/) { in_front = 1; next }
        fail("문서 머리말(---)이 필요합니다.", NR)
    }
    if (in_front) {
        if ($0 ~ /^(---|\.\.\.)[[:blank:]]*$/) { in_front = 0; front_closed = 1; next }
        key = $0
        sub(/:.*$/, "", key)
        value = $0
        sub(/^[^:]*:[[:blank:]]*/, "", value)
        gsub(/^"|"$/, "", value)
        front[key] = value
        if (value ~ /\{\{/) fail(key " 값을 채우세요.", NR)
        next
    }

    line = uncomment($0, "body")
    sub(/[[:blank:]]+$/, "", line)

    if (line ~ /^##[[:blank:]]/) {
        if (section == "## 수용 기준") close_requirement()
        heading = line
        section = heading
        if (heading in required) {
            if (heading in seen) fail(heading " 제목이 중복됐습니다.", NR)
            seen[heading] = 1
        }
        next
    }
    if (line ~ /^#[[:blank:]]/) {
        if (section == "## 수용 기준") close_requirement()
        section = ""
        next
    }

    if (line ~ /\{\{[^}]*\}\}/) fail("채우지 않은 {{…}} 값이 있습니다.", NR)

    collect_pd(line, used)

    if (section == "## 수용 기준") {
        if (line ~ /^- \[[ xX]\][[:blank:]]+[^[:space:]]/) acceptance++
        if (line ~ /^### 요구사항:/) {
            close_requirement()
            acceptance++
            req_line = NR
            req_scenarios = 0
            req_current = 0
            req_reason = 0
            req_migration = 0
            req_kind = ""
            if (line ~ /\[추가\][[:blank:]]*$/) req_kind = "추가"
            else if (line ~ /\[변경\][[:blank:]]*$/) req_kind = "변경"
            else if (line ~ /\[삭제\][[:blank:]]*$/) req_kind = "삭제"
            else fail("요구사항 제목 끝에 [추가], [변경], [삭제] 중 하나를 붙이세요.", NR)
            if (req_kind == "변경" || req_kind == "삭제") changes++
        } else if (line ~ /^#### 시나리오:/) {
            if (!req_line) fail("시나리오는 요구사항(### 요구사항:) 아래에 둡니다.", NR)
            close_scenario()
            req_scenarios++
            scen_line = NR
        } else if (req_line) {
            if (line ~ /^- 결과:[[:blank:]]*[^[:space:]]/) scen_result = 1
            if (line ~ /^- 현재 사양:[[:blank:]]*[^[:space:]]/) req_current = 1
            if (line ~ /^- 이유:[[:blank:]]*[^[:space:]]/) req_reason = 1
            if (line ~ /^- 전환:[[:blank:]]*[^[:space:]]/) req_migration = 1
        }
    }
    if (section == "## 성공 기준" && line ~ /^- [^[:space:]]/) success++
    if (section == "## 미정 항목" && line ~ /\(차단\)/) {
        blocking++
        blocking_line[blocking] = NR
    }
}

END {
    if (section == "## 수용 기준") close_requirement()
    if (in_front) fail("문서 머리말의 종료 구분자가 필요합니다.")
    if (!("id" in front)) fail("머리말에 id가 필요합니다.")
    else if (front["id"] != name) fail("id(" front["id"] ")와 파일명(" name ")이 다릅니다.")
    if (!("status" in front)) fail("머리말에 status가 필요합니다.")
    else if (!(front["status"] in valid_status)) fail("status는 pending, progress, review, done, drop 중 하나여야 합니다.")

    for (h in required) if (!(h in seen)) fail(h " 섹션이 필요합니다.")
    if (("type" in front) && !(front["type"] in valid_type)) fail("type은 new 또는 change여야 합니다.")
    if (front["type"] == "new" && changes) fail("type: new인데 [변경]·[삭제] 요구사항이 있습니다. type: change로 바꾸세요.")

    for (id in used) if (!(id in known)) fail("결정 기록(decisions/decision-log.md)에 없는 번호: " id)

    if (ready) {
        if (front["review"] !~ /^passed/) fail("review가 passed가 아닙니다. spec-review 독립 검토를 먼저 받으세요.")
        if (!acceptance) fail("수용 기준을 하나 이상 적으세요.")
        if (!success) fail("성공 기준을 적으세요. 측정하지 않으면 `- 측정 안 함: 이유`.")
        for (i = 1; i <= blocking; i++) fail("구현을 막는 미정 항목(차단)이 남아 있습니다.", blocking_line[i])
    }

    if (invalid) exit 1
    n = 0
    for (id in used) n++
    printf "양식 확인 완료 (수용 기준 %d개, 참조한 결정 %d개)\n", acceptance, n
}
' < "$file"); then
    :
else
    failed=1
fi

[ -n "$cp_report" ] && printf '%s\n' "$cp_report"
[ -n "$report" ] && printf '%s\n' "$report"
if [ "$failed" -ne 0 ]; then
    [ "$ready" -eq 1 ] && printf '%s\n' '넘기기 전 검사를 통과하지 못했습니다.' >&2
    exit 1
fi
[ "$ready" -eq 1 ] && printf '%s\n' '넘기기 전 검사 통과'
exit 0
