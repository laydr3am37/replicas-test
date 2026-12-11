#!/usr/bin/env bash
# 宏观数据每日更新（GitHub Actions 调用；也可在本机 DRY_RUN=1 手动跑一遍验证）
#
# 做什么：跑 fetch_macro.py 抓 6 个标的近 1 年日线 → 只把公开文件 public/macro.json 提交并推送。
# 安全边界（改这里之前先读一遍）：
#   公开 → public/macro.json        ← 本脚本唯一会写的仓库文件
#   私人 → data.json / public/assets.json / public/concerts.json / .notes-service.key
#          都在 .gitignore 里，本脚本检查它们没有被 Git 跟踪，且绝不 add 它们；
#          也不跑 build.py（build.py 要读私人 data.json，跑不了也不该在 Actions 里跑）。
#
# 用法：
#   bash scripts/macro_daily.sh            # Actions 里：抓取 → 校验 → 提交 → 推送
#   DRY_RUN=1 bash scripts/macro_daily.sh  # 本机：只抓取并打印校验信息，不改仓库
set -euo pipefail
cd "$(dirname "$0")/.."

DRY_RUN="${DRY_RUN:-0}"

echo "== 0/4 安全闸门：私人文件绝不能出现在 Git 跟踪里"
tracked=$(git ls-files -- data.json public/assets.json public/concerts.json .notes-service.key || true)
if [ -n "$tracked" ]; then
  echo "::error::私人文件出现在 Git 跟踪列表：$tracked —— 拒绝继续"
  exit 1
fi
echo "   ✓ 私人文件均未被跟踪"

echo "== 1/4 抓取日线（fetch_macro.py，仅标准库，免 API Key）"
# 数据源偶发 429 / 连接重置：脚本内部对单个标的已有退避重试，这里再给整体 3 轮机会
FETCH_ARGS=""
if [ "$DRY_RUN" = "1" ]; then FETCH_ARGS="--check"; fi
ok=0
for i in 1 2 3; do
  echo "   第 $i 轮"
  if python3 fetch_macro.py $FETCH_ARGS; then ok=1; break; fi
  if [ "$i" != "3" ]; then echo "   第 $i 轮失败，60 秒后重试"; sleep 60; fi
done
if [ "$ok" != "1" ]; then
  echo "::error::三轮抓取均失败，本次不写文件、不提交"
  exit 1
fi

if [ "$DRY_RUN" = "1" ]; then
  echo "== DRY_RUN：跳过校验文件 / 提交 / 推送（public/macro.json 未被改写）"
  exit 0
fi

echo "== 2/4 校验产出（6 个标的 / 365 天 / 合法 JSON）"
python3 - <<'PY'
import json
d = json.load(open("public/macro.json", encoding="utf-8"))
assert len(d.get("assets") or []) == 6, "标的数量不是 6"
assert len(d.get("days") or []) == 365, "天数不是 365"
assert all(a.get("last", {}).get("price") is not None for a in d["assets"]), "有标的没有最新价"
print("   generated_at =", d["meta"]["generated_at"])
for a in d["assets"]:
    print(f"   {a['key']:4s} {a['name']:8s} {a['last']['date']} = {a['last']['price']}")
PY

echo "== 3/4 有变化才提交（只 add public/macro.json）"
git config user.name  "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add -- public/macro.json
if git diff --cached --quiet; then
  echo "   public/macro.json 无变化，不提交"
  exit 0
fi
git commit -q -m "宏观数据自动更新 $(TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M')（GitHub Actions）"
echo "   已提交：$(git log -1 --oneline)"

echo "== 4/4 推送到 main"
for i in 1 2 3; do
  if git push origin HEAD:main; then
    echo "   ✓ 已推送 $(git rev-parse --short HEAD)"
    exit 0
  fi
  echo "   推送失败（第 $i 次），先 rebase 远端再试"
  if [ "$i" = "3" ]; then
    echo "::error::推送三次失败"
    exit 1
  fi
  git pull --rebase -q origin main
done
