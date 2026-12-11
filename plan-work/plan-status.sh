#!/bin/sh
# 기획 작업 현황: 진행 중인 기획, 사람 작업, 남은 미정 결정
#   sh plan-work/plan-status.sh [--all]   --all이면 done·drop도 보여 준다

all=0
[ "${1:-}" = "--all" ] && all=1

dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$dir" || exit 1

summary() {
    LC_ALL=C awk '
    NR == 1 && /^---[[:blank:]]*$/ { front = 1; next }
    front && /^(---|\.\.\.)[[:blank:]]*$/ { front = 0; next }
    front {
        key = $0; sub(/:.*$/, "", key)
        value = $0; sub(/^[^:]*:[[:blank:]]*/, "", value); gsub(/^"|"$/, "", value)
        meta[key] = value
        next
    }
    /^## 체크포인트/ { cp = 1; next }
    /^##?[[:blank:]]/ { cp = 0 }
    cp && /^- \[[ xX]\] CP-/ { total++; if ($0 !~ /^- \[ \]/) done++ }
    END {
        status = meta["status"]; if (status == "") status = "?"
        line = sprintf("  [%s] %s  %s", status, FILENAME_ARG, meta["task"])
        if (total) line = line sprintf("  (체크포인트 %d/%d", done, total) ")"
        if (meta["review"] != "" && meta["review"] != "pending") line = line "  review: " meta["review"]
        if (meta["handoff"] != "" && meta["handoff"] != "pending") line = line "  -> " meta["handoff"]
        print line
    }' FILENAME_ARG="$1" "$1"
}

printf '%s\n' '기획 작업'
found=0
for file in $(find . -path ./_templates -prune -o -path ./archive -prune -o -path ./manual-task -prune \
        -o -path ./inputs -prune -o -path ./decisions -prune -o -type f -name '*.md' -print | sort); do
    case "$file" in
        */pending/*|*/progress/*) ;;
        */done/*|*/drop/*) [ "$all" -eq 1 ] || continue ;;
        *) continue ;;
    esac
    summary "${file#./}"
    found=1
done
[ "$found" -eq 1 ] || printf '%s\n' '  없음'

printf '\n%s\n' '사람 작업 (manual-task)'
found=0
for file in $(find manual-task -type f -name '*.md' 2>/dev/null | sort); do
    status=$(LC_ALL=C awk '/^status:/ { sub(/^status:[[:blank:]]*/, ""); gsub(/"/, ""); print; exit }' "$file")
    [ "$status" = "done" ] && [ "$all" -eq 0 ] && continue
    summary "$file"
    found=1
done
[ "$found" -eq 1 ] || printf '%s\n' '  없음'

printf '\n%s\n' '미정 결정 (decisions/decision-log.md)'
LC_ALL=C awk '
function uncomment(line,    out, marker) {
    out = ""
    while (length(line)) {
        if (c) { marker = index(line, "-->"); if (!marker) return out; c = 0; line = substr(line, marker + 3) }
        else { marker = index(line, "<!--"); if (!marker) return out line; c = 1; out = out substr(line, 1, marker - 1); line = substr(line, marker + 4) }
    }
    return out
}
{
    line = uncomment($0)
    if (line ~ /^- PD-[0-9][0-9]+[[:blank:]]+\[/) {
        if (open_item) print open_item
        open_item = ""
        if (line ~ /\[미정\]/) { open_item = "  " substr(line, 3); count++ }
        next
    }
    if (open_item && line ~ /^  - 차단:[[:blank:]]*예/) { open_item = open_item "  (차단)"; blocking++ }
}
END {
    if (open_item) print open_item
    if (!count) print "  없음"
    else printf "  합계 %d개, 차단 %d개\n", count, blocking
}' decisions/decision-log.md 2>/dev/null || printf '%s\n' '  결정 기록 파일이 없습니다'
