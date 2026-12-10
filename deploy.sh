#!/usr/bin/env bash
# 一条命令完成 MR.7 数据看板的发布：提交 → 推送 → 等 Pages 重建 → 线上实测。
# 站点已开通（main / 根目录，构建类型 legacy），推送后 GitHub 会自动重建，不用再调 /pages。
set -euo pipefail
cd "$(dirname "$0")"

REPO="laydr3am37/replicas-test"
URL="https://laydr3am37.github.io/replicas-test/"
MSG="${1:-更新看板数据 $(date '+%Y-%m-%d %H:%M')}"

echo "== 1/4 提交改动"
git add -A
if git diff --cached --quiet; then
  echo "   没有改动，直接用现有 commit"
else
  git commit -q -m "$MSG"
  echo "   已提交：$(git log -1 --oneline)"
fi

echo "== 2/4 推送到 main"
git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/${REPO}.git"
git push -q -u origin main
echo "   已推送：$(git rev-parse --short HEAD)"

echo "== 3/4 等 Pages 重建（最多约 3 分钟）"
for i in $(seq 1 18); do
  st=$(gh api "/repos/${REPO}/pages" --jq '.status' 2>/dev/null || echo "unknown")
  echo "   [$i] status=${st}"
  [ "$st" = "built" ] && break
  sleep 10
done

echo "== 4/4 线上实测"
for p in / /data.json /public/hotspots.json /public/concerts.json /public/prices.json /public/macro.json /public/assets.json /public/vendor/echarts.min.js; do
  printf "   %-26s " "$p"
  curl -s -o /dev/null -w 'HTTP %{http_code}\n' "${URL%/}$p"
done
echo "完成。地址：${URL}"
