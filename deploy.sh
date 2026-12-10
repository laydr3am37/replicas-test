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

echo "== 3/4 等 Pages 重建（等到最新构建的 commit 就是本地 HEAD，最多约 4 分钟）"
HEAD_SHA=$(git rev-parse HEAD)
SHORT=${HEAD_SHA:0:7}
BUILT=""
for i in $(seq 1 24); do
  info=$(gh api "/repos/${REPO}/pages/builds/latest" --jq '.commit + " " + .status' 2>/dev/null || echo "none unknown")
  commit=${info%% *}
  st=${info##* }
  echo "   [$i] 线上构建 commit=${commit:0:7} status=${st} ｜ 本地 ${SHORT}"
  # 旧构建的 built 状态不算数：必须这次推送的 commit 自己变成 built
  if [ "$commit" = "$HEAD_SHA" ] && [ "$st" = "built" ]; then BUILT=1; break; fi
  sleep 10
done
if [ -z "$BUILT" ]; then
  echo "   !! 4 分钟内没等到 ${SHORT} 的 built 状态，继续做线上实测，以实测结果为准"
fi

echo "== 4/4 线上实测"
for p in / /data.json /public/hotspots.json /public/concerts.json /public/prices.json /public/macro.json /public/assets.json /public/vendor/echarts.min.js; do
  printf "   %-26s " "$p"
  curl -s -o /dev/null -w 'HTTP %{http_code}\n' "${URL%/}$p"
done

# 线上 index.html 必须和本地字节一致（加 ?v= 绕开 CDN 缓存；不一致多半是还没刷完，稍后重跑即可）
hash_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum | cut -d' ' -f1
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 | cut -d' ' -f1
  else md5sum | cut -d' ' -f1
  fi
}
LOCAL_HASH=$(hash_of < index.html)
REMOTE_HASH=$(curl -s "${URL%/}/?v=${SHORT}" | hash_of)
printf "   %-26s " "index.html 内容"
if [ "$LOCAL_HASH" = "$REMOTE_HASH" ]; then
  echo "与本地一致 ✓（${SHORT}）"
else
  echo "与本地不一致（本地 ${LOCAL_HASH:0:8} / 线上 ${REMOTE_HASH:0:8}）——多为 CDN 未刷新，稍后重跑 ./deploy.sh"
fi
echo "完成。地址：${URL}"
