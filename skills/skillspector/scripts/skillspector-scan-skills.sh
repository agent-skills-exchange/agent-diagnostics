#!/usr/bin/env bash
# Scan agent skills with NVIDIA SkillSpector (static, --no-llm).
#
# Local hardening around known SkillSpector gaps:
#   - Reject bytecode, internal links and special files without modifying inputs.
#     Scan a verified copy through the managed isolation/resource boundary.
#   - Prefer per-skill .skillspector-baseline.yaml so trusted power skills
#     only surface *new* findings (recursive multi-skill cannot share one
#     baseline — see SkillSpector docs/SUPPRESSION.md).
#   - Exit non-zero when any skill still has HIGH/CRITICAL after baseline,
#     or risk score above --max-score.
#
# Usage:
#   skillspector-scan-skills                     # explicit SKILLSPECTOR_SKILLS_ROOT
#   skillspector-scan-skills path/to/skill       # one skill dir
#   skillspector-scan-skills --write-baseline SKILL_DIR
#   skillspector-scan-skills --show-suppressed
#
# Requires: the approved pinned skillspector runtime; see ../managed.md.
set -euo pipefail

WRAPPER_DIR="$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")"

SKILLSPECTOR_BIN="${SKILLSPECTOR_BIN:-$(command -v skillspector || true)}"
DEFAULT_ROOT="${SKILLSPECTOR_SKILLS_ROOT:-}"
MAX_SCORE="${SKILLSPECTOR_MAX_SCORE:-50}"
SHOW_SUPPRESSED=0
WRITE_BASELINE=""
TARGETS=()

usage() {
  sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
  echo "Options:"
  echo "  --max-score N          Fail if risk_score > N (default: ${MAX_SCORE})"
  echo "  --show-suppressed      Pass through to skillspector scan"
  echo "  --write-baseline DIR   Generate/overwrite DIR/.skillspector-baseline.yaml and exit"
  echo "  -h, --help             This help"
}

die() { echo "skillspector-scan-skills: $*" >&2; exit 2; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --max-score)
      [[ $# -ge 2 ]] || die "--max-score needs a value"
      MAX_SCORE="$2"
      shift 2
      ;;
    --show-suppressed) SHOW_SUPPRESSED=1; shift ;;
    --write-baseline)
      [[ $# -ge 2 ]] || die "--write-baseline needs a skill directory"
      WRITE_BASELINE="$2"
      shift 2
      ;;
    --) shift; TARGETS+=("$@"); break ;;
    -*) die "unknown option: $1" ;;
    *) TARGETS+=("$1"); shift ;;
  esac
done

[[ -n "$SKILLSPECTOR_BIN" && -x "$SKILLSPECTOR_BIN" ]] \
  || die "approved skillspector runtime not found; see skillspector/managed.md"

write_baseline() {
  local dir="$1"
  [[ -d "$dir" ]] || die "not a directory: $dir"
  [[ -f "$dir/SKILL.md" ]] || die "no SKILL.md in $dir"
  python3 -I -B "$WRAPPER_DIR/skillspector_snapshot.py" check "$dir"
  local out="$dir/.skillspector-baseline.yaml"
  local reason="${SKILLSPECTOR_BASELINE_REASON:-Host-reviewed skill — accepted static findings; regenerate after SkillSpector upgrade or material skill change}"
  echo "Writing baseline → $out"
  "$SKILLSPECTOR_BIN" baseline "$dir" --no-llm -o "$out" --reason "$reason"
}

list_skill_dirs() {
  local root="$1"
  local -n destinations="$2"
  destinations=()
  local d
  # Prefer real directories with SKILL.md; follow one level of symlinks
  # and de-dupe by realpath so we do not double-scan.
  declare -A seen=()
  local real
  for d in "$root"/*/; do
    [[ -d "$d" ]] || continue
    IFS= read -r -d '' real < <(readlink -fz -- "$d") \
      || die "cannot resolve skill directory: $d"
    [[ -f "$real/SKILL.md" ]] || continue
    [[ -z "${seen[$real]+x}" ]] || continue
    seen[$real]=1
    destinations+=("$real")
  done
}

scan_one() {
  local dir="$1"
  [[ "$dir" != / && "$dir" != /tmp ]] || { echo "FAIL  broad source target" >&2; return 1; }
  local tmp
  tmp="$(mktemp /tmp/skillspector-XXXXXXXX.json)"
  local args=()
  if [[ "$SHOW_SUPPRESSED" -eq 1 ]]; then
    args+=(--show-suppressed)
  fi

  # The managed job includes preparation, scanner execution and validation.
  local py_rc=0 summary err
  err="$(mktemp /tmp/skillspector-err-XXXXXXXX)"
  set +e
  summary="$(python3 -I -B "$WRAPPER_DIR/skillspector_run.py" "$dir" "$SKILLSPECTOR_BIN" "$tmp" "$MAX_SCORE" "${args[@]}" 2>"$err")"
  py_rc=$?
  set -e
  if [[ -z "$summary" ]]; then
    echo "FAIL  managed scanner produced no verdict  $dir" >&2
    [[ -s "$err" ]] && sed -n '1,20p' "$err" >&2
    rm -f "$tmp" "$err"
    return 1
  fi
  if [[ -s "$err" ]]; then
    sed -n '1,20p' "$err" >&2
  fi
  rm -f "$err"
  echo "$summary" | awk -F'\t' '{
    printf "%-4s  score=%-3s %-8s  issues=%-3s suppressed=%-3s  %s%s\n", $1, $2, $3, $4, $5, $6, ($8 != "" ? " [" $8 "]" : "")
  }'
  if [[ $py_rc -ne 0 ]]; then
    echo "skillspector-scan-skills: findings retained: $tmp" >&2
  else
    rm -f "$tmp"
  fi
  return "$py_rc"
}

if [[ -n "$WRITE_BASELINE" ]]; then
  IFS= read -r -d '' baseline_target < <(readlink -fz -- "$WRITE_BASELINE") \
    || die "cannot resolve baseline directory: $WRITE_BASELINE"
  write_baseline "$baseline_target"
  exit 0
fi

if [[ ${#TARGETS[@]} -eq 0 ]]; then
  [[ -n "$DEFAULT_ROOT" ]] || die "supply targets or an explicit SKILLSPECTOR_SKILLS_ROOT"
  IFS= read -r -d '' ROOT < <(readlink -fz -- "$DEFAULT_ROOT") \
    || die "cannot resolve skills root: $DEFAULT_ROOT"
  [[ -d "$ROOT" ]] || die "skills root not found: $ROOT"
  list_skill_dirs "$ROOT" TARGETS
  [[ ${#TARGETS[@]} -gt 0 ]] || die "no SKILL.md directories under $ROOT"
else
  resolved=()
  for t in "${TARGETS[@]}"; do
    IFS= read -r -d '' r < <(readlink -fz -- "$t") \
      || die "cannot resolve target: $t"
    [[ -d "$r" ]] || die "not a directory: $t"
    if [[ -f "$r/SKILL.md" ]]; then
      resolved+=("$r")
    else
      # treat as a skills root
      more=()
      list_skill_dirs "$r" more
      [[ ${#more[@]} -gt 0 ]] || die "no SKILL.md directories under $r"
      resolved+=("${more[@]}")
    fi
  done
  TARGETS=("${resolved[@]}")
  # de-dupe
  declare -A seen2=()
  uniq=()
  for r in "${TARGETS[@]}"; do
    [[ -z "${seen2[$r]+x}" ]] || continue
    seen2[$r]=1
    uniq+=("$r")
  done
  TARGETS=("${uniq[@]}")
fi

echo "skillspector-scan-skills: scanning ${#TARGETS[@]} skill(s); max_score=${MAX_SCORE}; bin=$SKILLSPECTOR_BIN"
fail_count=0
for dir in "${TARGETS[@]}"; do
  if ! scan_one "$dir"; then
    fail_count=$((fail_count + 1))
  fi
done

if [[ "$fail_count" -gt 0 ]]; then
  echo "skillspector-scan-skills: $fail_count skill(s) failed gate" >&2
  exit 1
fi
echo "skillspector-scan-skills: all clear"
exit 0
