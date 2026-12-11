#!/bin/sh

ready=0
if [ "${1:-}" = "--ready" ]; then
    ready=1
    shift
fi

if [ "$#" -ne 1 ]; then
    printf '%s\n' '사용법: sh agent-work/checkpoint.sh [--ready] <task.md>' >&2
    exit 2
fi

if [ ! -f "$1" ] || [ ! -r "$1" ]; then
    printf '작업 파일을 읽을 수 없습니다: %s\n' "$1" >&2
    exit 1
fi

if report=$(LC_ALL=C awk -v ready="$ready" '
function fail(message, line_number) {
    if (line_number) {
        printf "줄 %d: %s\n", line_number, message
    } else {
        print message
    }
    invalid = 1
}

function fenced(line,    candidate, mark, width) {
    candidate = line
    sub(/^ */, "", candidate)
    if (length(line) - length(candidate) <= 3 && match(candidate, /^(```+|~~~+)/)) {
        mark = substr(candidate, 1, 1)
        width = RLENGTH
        if (!fence_mark) {
            fence_mark = mark
            fence_width = width
        } else if (mark == fence_mark && width >= fence_width &&
                   substr(candidate, width + 1) ~ /^[[:blank:]]*$/) {
            fence_mark = ""
        }
        return 1
    }
    return fence_mark != ""
}

function uncomment(line,    out, marker) {
    while (length(line)) {
        if (in_comment) {
            marker = index(line, "-->")
            if (!marker) return out
            in_comment = 0
            line = substr(line, marker + 3)
        } else {
            marker = index(line, "<!--")
            if (!marker) return out line
            in_comment = 1
            out = out substr(line, 1, marker - 1)
            line = substr(line, marker + 4)
        }
    }
    return out
}

{
    sub(/\r$/, "")
    if (NR == 1 && $0 ~ /^---[[:blank:]]*$/) {
        in_frontmatter = 1
        next
    }
    if (in_frontmatter) {
        if ($0 ~ /^(---|\.\.\.)[[:blank:]]*$/) in_frontmatter = 0
        next
    }
    line = (!in_comment && fenced($0)) ? "" : uncomment($0)
    sub(/[[:blank:]]+$/, "", line)

    if (previous_id) {
        if (line ~ /^  - 근거:([[:blank:]]|$)/) {
            evidence = line
            sub(/^  - 근거:[[:blank:]]*/, "", evidence)
            if (previous_checked && evidence == "") {
                fail(previous_id "의 근거를 입력하세요.", NR)
            }
            previous_id = ""
            next
        }
        if (previous_checked) fail(previous_id " 바로 아래에 근거를 적으세요.", NR - 1)
        previous_id = ""
    }

    heading = line
    sub(/^ ? ? ?/, "", heading)
    sub(/[[:blank:]]+#+$/, "", heading)
    if (heading == "## 체크포인트") {
        if (++sections > 1) fail("체크포인트 제목을 한 번만 사용하세요.", NR)
        in_section = 1
        next
    }
    if (heading ~ /^##?([[:blank:]]|$)/) in_section = 0
    if (!in_section || line == "") next

    if (line !~ /^- \[[ xX]\] CP-[0-9][0-9]+[[:blank:]]+[^[:space:]]/) {
        fail("체크포인트를 - [ ] CP-01 <확인할 단계> 형식으로 적으세요.", NR)
        next
    }

    entry = substr(line, 7)
    id = entry
    sub(/[[:blank:]].*$/, "", id)
    number = substr(id, 4)
    sub(/^0+/, "", number)
    if (number == "") {
        fail("체크포인트 번호는 1 이상이어야 합니다.", NR)
        next
    }
    if (("CP-" number) in seen) {
        fail("중복된 체크포인트 번호 " id, NR)
        next
    }
    seen["CP-" number] = 1
    previous_id = id
    previous_checked = substr(line, 4, 1) != " "
    total++
    if (previous_checked) checked++
    else if (next_entry == "") next_entry = entry
}

END {
    if (previous_id && previous_checked) fail(previous_id " 바로 아래에 근거를 적으세요.", NR)
    if (in_frontmatter) fail("문서 머리말의 종료 구분자가 필요합니다.")
    else if (!sections) fail("## 체크포인트 섹션이 필요합니다.")
    else if (!total && !invalid) fail("체크포인트를 하나 이상 적으세요.")
    if (invalid) exit 1

    printf "체크포인트 %d/%d 완료\n", checked, total
    if (next_entry != "") printf "다음 확인: %s\n", next_entry
    if (ready && checked < total) exit 1
}
' < "$1"); then
    printf '%s\n' "$report"
else
    printf '%s\n' "$report" >&2
    exit 1
fi
