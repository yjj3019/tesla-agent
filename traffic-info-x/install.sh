#!/usr/bin/env bash
# traffic-info-x (Grok 스킬) 설치 스크립트 — 로컬 체크아웃에서 실행
# 사용: ./install.sh [스킬 디렉터리]
set -euo pipefail

SKILL_NAME="traffic-info-x"
RUNTIME_FILES=(SKILL.md references engine.py)   # 런타임에 필요한 파일만 복사 (engine.py는 스크립트 실행 환경에서만 쓰임)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
[[ -f "$SCRIPT_DIR/SKILL.md" ]] || { echo "SKILL.md가 없습니다. 저장소를 clone한 뒤 그 안에서 실행하세요." >&2; exit 1; }

TARGET_DIR="${1:-}"
if [[ -z "$TARGET_DIR" ]]; then
  for d in "$HOME/.grok/skills" "./skills"; do
    [[ -d "$d" ]] && { TARGET_DIR="$d"; break; }
  done
fi
TARGET_DIR="${TARGET_DIR:-$HOME/.grok/skills}"
mkdir -p "$TARGET_DIR"
DEST="$(cd "$TARGET_DIR" && pwd -P)/$SKILL_NAME"

# 원본과 같거나 상위·하위 관계면 중단 (원본 삭제 방지)
case "$SCRIPT_DIR/" in "$DEST/"*) bad=1 ;; *) bad=0 ;; esac
case "$DEST/" in "$SCRIPT_DIR/"*) bad=1 ;; esac
if [[ $bad == 1 ]]; then
  echo "설치 위치($DEST)가 원본($SCRIPT_DIR)과 겹칩니다. 다른 디렉터리를 지정하세요." >&2
  exit 1
fi

# 기존 설치본은 삭제하지 않고 백업
if [[ -e "$DEST" || -L "$DEST" ]]; then
  BACKUP="$DEST.bak.$(date +%Y%m%d%H%M%S)"
  mv -- "$DEST" "$BACKUP"
  echo "기존 설치본 백업: $BACKUP"
fi

mkdir -p "$DEST"
for f in "${RUNTIME_FILES[@]}"; do cp -r "$SCRIPT_DIR/$f" "$DEST/"; done

echo "설치 완료: $DEST"
echo "에이전트를 재시작한 뒤 '경로 교통정보 요약' / '교통정보 요약' / '주변 교통정보'로 호출하세요."
echo "검증(저장소에서): python3 $SCRIPT_DIR/eval_pipeline.py"
