#!/usr/bin/env bash
# 一条命令完成看板到 replicas-test 的推送 + 开启 GitHub Pages + 轮询 + 实测。
# 前置：仓库 laydr3am37/replicas-test 已存在，且已给 Pickle App 授权（Repository access）。
set -euo pipefail
cd "$(dirname "$0")"

REPO="laydr3am37/replicas-test"
URL="https://laydr3am37.github.io/replicas-test/"

echo "== 1/4 推送到 main"
git remote remove origin 2>/dev/null || true
git remote add origin "https://github.com/${REPO}.git"
git push -u origin main

echo "== 2/4 开启 Pages（main / 根目录）"
gh api -X POST "/repos/${REPO}/pages" -f "source[branch]=main" -f "source[path]=/" 2>&1 || \
  echo "!! POST /pages 失败：多半是 App 缺 Pages 写权限。请在仓库 Settings → Pages 手动选 main /(root) 保存。"

echo "== 3/4 轮询构建状态（最多约 3 分钟）"
for i in $(seq 1 18); do
  st=$(gh api "/repos/${REPO}/pages" --jq '.status' 2>/dev/null || echo "unknown")
  echo "  [$i] status=${st}"
  [ "$st" = "built" ] && break
  sleep 10
done

echo "== 4/4 实测访问 ${URL}"
code=$(curl -s -o /tmp/mr7-dash.html -w '%{http_code}' "$URL")
echo "  HTTP ${code}"
grep -c "MR.7" /tmp/mr7-dash.html || true
echo "完成。地址：${URL}"
