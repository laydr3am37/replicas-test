#!/usr/bin/env bash
# 一条命令完成 MR.7 数据看板的发布：构建 → 私人数据进 KV → 提交 → 推送 → 等 Pages 重建 → 线上实测。
# 站点已开通（main / 根目录，构建类型 legacy），推送后 GitHub 会自动重建，不用再调 /pages。
#
# 分层（2026-12-11 起）：
#   公开：热点 / 数码神价 / 价格走势 / 宏观趋势  → 进仓库、上 GitHub Pages
#   私人：日历清单 / 资产与价格 / 演唱会动态 / 盯梢任务 / 备注 → 只进 Cloudflare KV，PIN 解锁才给
#   所以 data.json、public/assets.json、public/concerts.json 都 .gitignore 掉，绝不入库。
#
# 域名（2026-12-12 起，自有域名 + Cloudflare 橙云，国内可直连）：
#   页面  https://panel.l37.loc.cc/   → CNAME laydr3am37.github.io；仓库根的 CNAME 文件锁死域名，删了 Pages 域名就掉
#   接口  https://api.l37.loc.cc      → Cloudflare 转发 Worker → mr7-notes-api.laydr3am37.workers.dev
#   workers.dev 与 github.io/replicas-test 在境内多被拦，只当兜底直连，不再是线上主地址。
#   本机脚本 sync_private.py 仍直连 workers.dev（不走浏览器，多一跳转发没意义）。
set -euo pipefail
cd "$(dirname "$0")"

REPO="laydr3am37/replicas-test"
URL="https://panel.l37.loc.cc/"
API="https://api.l37.loc.cc"
OLD_URL="https://laydr3am37.github.io/replicas-test/"
MSG="${1:-更新看板数据 $(date '+%Y-%m-%d %H:%M')}"

echo "== 0/6 对齐远端（Actions 可能刚推过 public/macro.json，先合进来再构建）"
git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/${REPO}.git"
git fetch -q origin main
if ! git merge-base --is-ancestor origin/main HEAD; then
  echo "   远端有新提交（多半是 Actions 的宏观更新），先 rebase"
  git pull --rebase --autostash -q origin main
fi

echo "== 1/6 构建（公开部分内嵌 + public/feed.json）"
CNAME_WANT="panel.l37.loc.cc"
if [ "$(cat CNAME 2>/dev/null)" != "$CNAME_WANT" ]; then
  echo "   !! 仓库根 CNAME 文件不是 $CNAME_WANT，先修好再发布（否则面板域名会掉回 github.io）" >&2
  exit 1
fi
python3 build.py

echo "== 2/6 私人数据推进 Cloudflare KV"
python3 sync_private.py || echo "   !! 私人数据没同步成功：线上私人页会是上一次的数据，其余照常发布"

echo "== 3/6 提交改动"
forgotten=$(git ls-files -- data.json public/assets.json public/concerts.json .notes-service.key)
if [ -n "$forgotten" ]; then
  echo "   !! 私人文件还在 Git 跟踪里：$forgotten —— 先 git rm --cached" >&2
  exit 1
fi
git add -A
if git diff --cached --quiet; then
  echo "   没有改动，直接用现有 commit"
else
  git commit -q -m "$MSG"
  echo "   已提交：$(git log -1 --oneline)"
fi

echo "== 4/6 推送到 main"
git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/${REPO}.git"
# 远端可能已经往前走：宏观数据由 GitHub Actions 每天 08:00 直接推 public/macro.json，不先 rebase 会 non-fast-forward
git fetch -q origin main
if ! git merge-base --is-ancestor origin/main HEAD; then
  echo "   远端有新提交（多半是 Actions 的宏观更新），先 rebase"
  git pull --rebase -q origin main
fi
git push -q -u origin main
echo "   已推送：$(git rev-parse --short HEAD)"

echo "== 5/6 等 Pages 重建（等到最新构建的 commit 就是本地 HEAD，最多约 4 分钟）"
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

echo "== 6/6 线上实测（主地址 $URL）"
printf "   %-30s " "Pages 自定义域名"
gh api "/repos/${REPO}/pages" --jq '.cname + " ｜ https_enforced=" + (.https_enforced|tostring)' 2>/dev/null || echo "（查不到）"
for p in / /public/feed.json /public/hotspots.json /public/prices.json /public/macro.json /public/vendor/echarts.min.js; do
  printf "   %-30s " "$p"
  curl -s -o /dev/null -w 'HTTP %{http_code}\n' "${URL%/}$p"
done
echo "   --- 私人数据必须 404（不再公开） ---"
for p in /data.json /public/assets.json /public/concerts.json; do
  code=$(curl -s -o /dev/null -w '%{http_code}' "${URL%/}$p")
  printf "   %-30s HTTP %s" "$p" "$code"
  if [ "$code" = "404" ]; then echo "  ✓ 不公开"; else echo "  !! 仍在公开（要删掉/加 .gitignore 再推）"; fi
done
echo "   --- 接口门禁（走 api.l37.loc.cc 转发） ---"
printf "   %-30s " "/health"
curl -s -o /dev/null -w 'HTTP %{http_code}（应为 200）\n' "${API}/health"
printf "   %-30s " "/private 无 token"
curl -s -o /dev/null -w 'HTTP %{http_code}（应为 401）\n' "${API}/private"
printf "   %-30s " "/notes 无 token"
curl -s -o /dev/null -w 'HTTP %{http_code}（应为 401）\n' "${API}/notes"
printf "   %-30s " "直连 workers.dev /health"
curl -s -o /dev/null -w 'HTTP %{http_code}（兜底，应为 200）\n' "https://mr7-notes-api.laydr3am37.workers.dev/health"

# 线上 index.html 必须和本地字节一致（加 ?v= 绕开 CDN 缓存；不一致多半是还没刷完，稍后重跑即可）
hash_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum | cut -d' ' -f1
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 | cut -d' ' -f1
  else md5sum | cut -d' ' -f1
  fi
}
LOCAL_HASH=$(hash_of < index.html)
REMOTE_HASH=$(curl -s "${URL%/}/?v=${SHORT}" | hash_of)
printf "   %-30s " "index.html 内容"
if [ "$LOCAL_HASH" = "$REMOTE_HASH" ]; then
  echo "与本地一致 ✓（${SHORT}）"
else
  echo "与本地不一致（本地 ${LOCAL_HASH:0:8} / 线上 ${REMOTE_HASH:0:8}）——多为 CDN 未刷新，稍后重跑 ./deploy.sh"
fi
echo "   --- 兜底地址（境内多被拦，仅备案） ---"
printf "   %-30s " "${OLD_URL}"
curl -s -o /dev/null -w 'HTTP %{http_code}（301 到自有域名属正常）\n' "$OLD_URL" || true
echo "完成。地址：${URL}"
