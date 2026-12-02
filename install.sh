#!/usr/bin/env bash
# 安装知衢技能：把五个技能目录复制到 AI 助手的技能文件夹。
# 用法：bash install.sh              自动装到已有的 Claude Code / Codex
#       bash install.sh --update     已装过时，用新版本替换
#       bash install.sh --dir 路径    装到指定的技能文件夹
#       bash install.sh --student    只装读研、求职（学生版），不装高考和八字
set -euo pipefail

SKILLS=(zhiqu zhiqu-grad zhiqu-career bazi zhiqu-shared)
STUDENT_SKILLS=(zhiqu-grad zhiqu-career zhiqu-shared zhiqu-student)
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UPDATE=0
TARGETS=()

while [ $# -gt 0 ]; do
  case "$1" in
    --update) UPDATE=1 ;;
    --student) SKILLS=("${STUDENT_SKILLS[@]}") ;;
    --dir) shift; TARGETS+=("${1:?--dir 后面要跟一个文件夹路径}") ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) echo "不认识的参数：$1（可用 --update、--student、--dir 路径）"; exit 1 ;;
  esac
  shift
done

if ! command -v python3 >/dev/null 2>&1; then
  echo "没有找到 python3。请先安装 Python 3.10 或更高版本：https://www.python.org/downloads/"
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "Python 版本太低（需要 3.10 或更高），当前是 $(python3 -V 2>&1)。"
  exit 1
fi

if [ ${#TARGETS[@]} -eq 0 ]; then
  [ -d "$HOME/.claude" ] && TARGETS+=("$HOME/.claude/skills")
  [ -d "$HOME/.codex" ] && TARGETS+=("$HOME/.codex/skills")
fi
if [ ${#TARGETS[@]} -eq 0 ]; then
  echo "没找到 Claude Code（~/.claude）或 Codex（~/.codex）。"
  echo "装好其中一个再运行，或者用 --dir 指定你的 AI 助手读取技能的文件夹。"
  exit 1
fi

# 从 git 检出安装时只复制仓库里登记的文件；本机自建的大数据库等未登记文件不跟着复制。
IN_GIT=0
if command -v git >/dev/null 2>&1 && git -C "$HERE" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  IN_GIT=1
fi
copy_skill() {
  if [ $IN_GIT -eq 1 ]; then
    mkdir -p "$2"
    local to; to="$(cd "$2" && pwd)"
    (cd "$HERE" && git ls-files -z -- "skills/$1" | while IFS= read -r -d '' f; do
      [ -f "$f" ] || continue
      t="$to/${f#skills/$1/}"
      mkdir -p "$(dirname "$t")"
      cp -p "$f" "$t"
    done)
  else
    cp -R "$HERE/skills/$1" "$2"
  fi
}

for dest in "${TARGETS[@]}"; do
  mkdir -p "$dest"
  echo "安装到 $dest"
  for s in "${SKILLS[@]}"; do
    [ -d "$HERE/skills/$s" ] || continue   # 学生版的 zhiqu-student 尚未加入时跳过
    if [ $IN_GIT -eq 1 ] && [ -z "$(git -C "$HERE" ls-files -- "skills/$s" | head -1)" ]; then continue; fi
    if [ -e "$dest/$s" ] && [ $UPDATE -eq 0 ]; then
      echo "  · $s 已存在，跳过（要换成新版本，加 --update 再运行）"
      continue
    fi
    rm -rf "${dest:?}/$s"
    copy_skill "$s" "$dest/$s"
    echo "  · $s"
  done
done

echo
echo "装好了。打开问卷填一份：https://wjsgzz.github.io/Zhiqu/"
echo "填完点“复制未加密版本”，粘贴给你的 AI 助手就能开始。"
