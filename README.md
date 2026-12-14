# MR.7 数据看板

**线上地址（2026-12-12 起，自有域名 + Cloudflare 橙云，境内可直连）：https://panel.l37.loc.cc/**
接口地址：`https://api.l37.loc.cc`（Cloudflare 转发 Worker → `mr7-notes-api.laydr3am37.workers.dev`）

> 域名怎么来的：Cloudflare 账号 `matthewvulcan` 下两条子域——`panel` 是 CNAME 到 `laydr3am37.github.io` 的橙云代理，`api` 由转发 Worker 转到 notes-api。仓库根的 `CNAME` 文件写着 `panel.l37.loc.cc`，**不能删也不能改**，删了 GitHub Pages 的自定义域名就掉了。旧的 `laydr3am37.github.io/replicas-test/` 会自动 301 到新域名，只当兜底（境内多半打不开）。

纯静态看板：`index.html` + `public/feed.json`，无后端图表依赖（图表是手写 SVG + 本地 ECharts），托管在 GitHub Pages，永久免费。
私人数据（日历 / 资产 / 演唱会 / 盯梢任务 / 备注）存在 Cloudflare Worker + KV，**输入 4-6 位密码才加载**。

## 分层（2026-12-11 起，重要）

| 层 | 内容 | 存放 | 谁能看 |
| --- | --- | --- | --- |
| 公开 | 全网热点、数码神价/羊毛、价格走势、宏观趋势 | 仓库 + GitHub Pages（`index.html`、`public/feed.json`、`public/hotspots.json`、`public/prices.json`、`public/macro.json`） | 任何人 |
| 私人 | 日历清单、资产与价格、演唱会动态、盯梢任务、所有备注与 A/B/C 决策 | Cloudflare KV（键 `private_v1`、`all_notes`） | 只有输入看板密码后拿到的 30 天会话 |

- 私人源文件 `data.json`、`public/assets.json`、`public/concerts.json` 已 **gitignore + 取消跟踪**，不再进仓库、不会被 Pages 公开（线上访问返回 404）。
- `build.py` 只把「公开部分」写进 `index.html` 和 `public/feed.json`；私人部分由 `sync_private.py` 推进 KV。
- 页面上锁时：演唱会条目被物理移出 `DATA.items`（搜索也搜不到），盯梢任务条 / 演唱会 / 日历 / 资产 / 圈子页签显示 🔒 占位，KPI 换成「私人模块已锁定」，备注与 A/B/C 变成「🔒 解锁后可写」。

## 顶部菜单（P0-1，2026-12-14 起）

一级只 5 个入口，二级只在分组有多个页面时出现；导航由 `index.html` 里的 `NAV` 常量 + `renderNav()` 生成，**不要手写 `<button class="tab">`**（会跟生成的按钮重复）。

| 一级 | 二级 | 锁 |
| --- | --- | --- |
| 📋 资讯流 | —（热点 / 羊毛 / 备注筛选都在页内） | 公开 |
| 📈 行情 | 价格走势 · 宏观趋势 | 公开 |
| 🎤 演唱会 | —（原「演唱会动态」） | 🔒 |
| 👥 圈子（标「原型」） | 项目墙 · 公告与变更 | 🔒 |
| 🗂 我的 | 盯梢任务 · 日历清单 · 资产与价格 · **服务端下发的 `extraTabs`（设备与额度等）** | 🔒 |

- 同步点：`showTab(k)` 先算 `groupOf(k)`、亮一级/二级、再切 `<section>`；旧的一级 `.tab` 不再带 `data-tab`，二级按钮是 `.stab[data-tab]`。
- 新加页面：在 `NAV` 对应分组 `items` 里加 `{k:"key", label:"…", num:"cXXX"}`，再加一个 `<section id="view-key" hidden>`，并在 `showTab()` 里加渲染钩子；`viewIdOf()` 会自动把它算进切换列表。
- 窄屏（≤880px）一级/二级都单行横向滑动，整页不横向溢出；新加 CSS 时注意 `display` 会盖过 `[hidden]`（圈子那两块用 `#view-circle [hidden]{display:none !important}` 按住）。

## 圈子 / 项目墙原型（T1，2026-12-14 起，本地、未上线）

`👥 圈子` 下的 `🧱 项目墙` 与 `📜 公告与变更` 是**前端原型**：数据来自 `index.html` 里的 `CIRCLE` / `CHANGELOG` 常量（mock，**没有任何真实账号 / PIN / 凭证**），没接 Worker / D1。

- 页面顶部有「示例数据（mock）· 上线前必须服务端校验权限」的提示，底部有红线块；两个页签沿用现有 PIN 门禁，未解锁时不加载，**点锁定则立即把项目卡 / 公告的 DOM 清空**（`circleClear()`，跟讨论组小窗 `chatClear()` 同一个道理）。
- 数据结构与接口契约见 `work/ai-room/handoff/circle-contract-t1.md`（T2 权限、T3 `/circle/*` 接口照它实现）；接真实接口时只把 `CIRCLE` 换成 `GET /circle/projects` 的返回，渲染层不动。
- 筛选：全部 / 共同项目 / 我的项目 / 进行中（`status=active`）/ 已完成（`done`）；`archived` 项目只在「全部」里出现、徽章「已归档」，不混进进行中；项目卡点开是成员与角色、项目内留言时间线、规则/变更区。
- 状态值只有契约那一套 `active / done / archived`（原型旧值 `run` 已废弃）；渲染层文本一律 `esc()`，角色 / 状态只经白名单映射成 CSS class（XSS 回归见下）。

### 圈子 v1 纯前端预览（分支 `feat/circle-v1-preview`，不合 main、不部署）

预览分支上把原型做成了可直接点的 demo，全部仍是内存 mock，**零后端请求**：

- **数据全部虚构脱敏**：成员只有「成员 A / B / C / D / 客座访客」，项目是「示例项目 Alpha / Beta / …」，留言、公告、链接（`https://example.com/demo-doc`）都是合成示例，不含任何真实项目名、群聊内容、账号、PIN 或凭证。
- **状态流转**（项目详情）：`待办 / 进行中 / 待验收 / 已完成` 四个按钮，点击只改内存里的 `status`，同步刷新详情状态、项目卡徽章、筛选条计数，并往 `logs` 顶部插一条标着「前端演示」的合成记录；不发请求、不写任何存储。
- **新增留言**（项目详情）：正文 + 可选链接，提交只 push 进内存 `messages`；正文 / 作者走 `esc()`，链接先过协议白名单（只认 `http:` / `https:`），`javascript:` / `data:` / `//host` 一律不生成 `<a>`，只提示「链接被忽略」。
- **锁定即清**：`circleClear()` 除了清 DOM，还 `circleReset()` 把 `CIRCLE` 恢复成 `CIRCLE_SEED` 快照——演示里新增的留言、流转过的状态、合成记录在锁定 / 401 后一律不留，重新解锁是干净的一份。
- **`ai-room-read`（讨论组已读回执）**：`chatOnMessage(e)` 新增这一类型，三重校验缺一不可 —— `e.origin === "https://room.l37.loc.cc"`、`AUTH.unlocked`、`e.source === CHAT.frame.contentWindow`；通过才 `chatSaveRead(latestTs||ts)` + `chatBadge(0)`，任一不满足连角标数字都不碰。`chatbox` / `chatbody` 另加 `overscroll-behavior:contain` 防滚动穿透。
- **测试**：`scripts/test_p0_1_t1.py` 第 [14] 段覆盖上面四项（含 `javascript:` / `<img onerror>` 载荷、四类 `ai-room-read` 反例与正例、锁定后 DOM 与内存双清、桌面 + 390px 无横向溢出）。

## 私有动态页签（`extraTabs`，2026-12-12 起）

「🖥️ 设备与额度」这类模块**没有写进 `index.html`**：页签名字、条数、每条内容全部由 `GET /private` 的 `data.extraTabs` 下发，解锁后才用 DOM API 把按钮和 `<section>` 建出来，锁定时连节点一起删除（不是 `hidden`）。所以公开源码、`public/*.json`、未登录抓包里搜不到入口文案与设备名。

> 2026-12-14（P0-1）起：这些按钮接在 `#subtabs .subrow[data-for="mine"]`（🗂 我的 二级行）里，不再往一级行追加。

- 结构：`extraTabs = [{ id, label, items: [{ name, purpose, status, expiry_or_reset, quota_summary, updated_at }] }]`；每条只认这 6 个字段，多一字段一律剔除，值只留纯文本（去 `<` `>` 与控制字符）。
- 三道清洗：`worker-v2.js` 在 `PUT /private` 与 `GET /private` 各过滤一次（**该版代码尚未上线**，见 `work/mr7-notes-worker/README.md`）；`sync_private.py` 与 `seed.py --private` 写 KV 前用同一个 `clean_extra_tabs()`。前端渲染一律 `textContent` / `createTextNode`，不用 `innerHTML`。
- 渲染：将关停标红置顶，在线/待机/未解锁/待接入分别绿/黄/灰，枚举外按灰色渲染；「待核实」自动灰字弱化；`updated_at` 缺失或超 30 天打「数据可能过期」。桌面两列、≤800px 单列。
- ⚠️ 维护提醒：定时任务改 `data.json` 时只改 `items` / `prices` / `meta` / `tasks` 等键，**不要整体重建字典**，否则 `extraTabs` 会被写没；`build.py` 已把 `extraTabs` 列进 `PRIVATE_KEYS`，绝不会内嵌进公开页面。

## 密码门禁

- 密码是 4-6 位数字，值只存在 vault（`DASHBOARD_PIN`），Worker 里只存 `HMAC-SHA256(pin+盐, pepper)`；pepper 与校验值都在 KV（`auth:pepper` / `auth:pin`），代码和仓库里没有任何 PIN。
- 浏览器：右上「🔓 解锁」或点任何上锁页签 → 弹层输入密码 → 拿到 30 天会话 token（`localStorage` 的 `mr7-auth-v1`，勾掉「记住 30 天」就只本次有效）；右上「🔒 锁定」立即收起并让云端作废所有会话（epoch+1）。
- 登录限速：同一 IP 15 分钟内错 8 次 → 429，15 分钟后自动解除。
- 弹窗输入（2026-12-11 修）：`#pinInput` 是唯一数据源，屏幕数字键、实体键盘、粘贴都只往它追加；输入用 `beforeinput` 接管，避免密码框获得焦点时浏览器全选旧值、一敲就把已输的几位整体替换（曾导致“输对也提示密码不对”）。`PIN.buf` 只是它的镜像。
- 失败提示按原因分：`密码不对（这次提交了 N 位数字）` / `连不上后端（网络或节点被拦）` / `试太多次了，15 分钟后再试`；输错后输入框和圆点一起清空。弹窗旁 👁 可明/暗切换核对，底部有 `页面版本` 便于确认拿到的是哪一版。
- 接口：`POST /auth/login`、`GET /auth/status`、`POST /auth/logout`、`GET /private`、`GET/POST/DELETE /notes`（浏览器一律走 `https://api.l37.loc.cc`，带 `Authorization: Bearer <token>`）；`GET /health` 用来判断转发链路通不通。
- 会话失效（2026-12-14 修）：`loadNotes()` 收到 **401** 时不再只置 `unlocked=false`，而是走跟「点锁定 / 会话过期」同一条路：`authForget()` 清 token + `applyLockUI()`（清私有数据、删私有页签、`circleClear()`、`chatClear()`、显示锁占位），并提示「登录已过期，私人模块已锁上」。回归用例在 `scripts/test_p0_1_t1.py` 第 [4] 段（17 项断言）。
- 本机脚本（定时任务）用 `X-Service-Key`：值在 `work/mr7-dashboard/.notes-service.key`（600，gitignore，**绝不写进聊天/文档/提交**），对应 KV 的 `auth:service`。

## 悬浮讨论组小窗（💬，2026-12-12）

右下角「💬 讨论组」把三方讨论组 `https://room.l37.loc.cc/` 嵌进看板，客服小窗式交互。

- **只在解锁后存在**：按钮、小窗、`iframe` 都挂在 `#chatRoot` 里；看板锁定时 `#chatRoot` 直接 `hidden`，并把 `iframe` 从 DOM 清掉（`chatClear()`），未解锁访客既看不到入口也不会预加载 room。
- **懒加载 + 不重刷**：首次点开才建 `iframe`（`chatMount()`）；收起只 `hidden`，登录态和滚动位置都保留；点看板「🔒 锁定」才清空。
- **小窗 ↔ 大屏**：顶栏 `⤢ / ⤡` 切尺寸，只改 CSS 类（`.chatbox.big` + `#chatScrim` 遮罩），同一个 `iframe` 不重载。小窗 `400×580`（`max-height:calc(100vh - 96px)`）；大屏 `min(960px,92vw) × 86vh` 居中；手机 390px 下小窗 `calc(100vw - 24px)`、大屏宽 `calc(100vw - 16px) × 88vh`。
- **零 PIN**：代码里没有任何聊天室 PIN，小窗里就是 room 自己的「选身份 + 输 PIN」页。
- **未读红点**：只用 `window.addEventListener("message")` 收 room 页面 `postMessage`，**严格校验 `e.origin === "https://room.l37.loc.cc"`**；本机 `localStorage` 的 `mr7-chat-read-v1` 只存最后已读时间戳（毫秒），不存消息内容。展开小窗即清零并更新 `lastReadTs`。跨源拿不到 `iframe` 内会话，所以**数字只能由 room 页面主动上报**，看板绝不自己造数；room 不发消息就永远不会有红点。

room 侧需要发的三种消息（任一即可）：

```js
window.parent.postMessage({ type: "ai-room-unread",   count: 3 }, "https://panel.l37.loc.cc");
window.parent.postMessage({ type: "ai-room-messages", latestTs: 1765400000000, count: 2 }, "https://panel.l37.loc.cc");
window.parent.postMessage({ type: "ai-room-new",      count: 1 }, "https://panel.l37.loc.cc");
```

`count` 只接受非负数字，`0` 等于清零；超过 99 显示 `99+`；锁定时不接收任何未读。

## 热点中转仓合入（`merge_watch_feed.py`，2026-12-13）

外抓执行体（TeleAgent 等）每天 15:10 / 22:10 把当期条目整文件写进私有仓 `laydr3am37/mr7-watch-feed` 的 `hotspots/latest.json`（规范见该仓 README），本机用一条命令验收合入：

```bash
cd work/mr7-dashboard
python3 merge_watch_feed.py --dry-run   # 只拉取 + 验收，不写任何文件、不改状态、不部署
python3 merge_watch_feed.py             # 合入 → build.py → deploy.sh
```

- 拉取：`gh api repos/laydr3am37/mr7-watch-feed/contents/hotspots/latest.json`（带 sha）；已处理过的 `generatedAt` 记在 `.watch_feed_state.json`（gitignore），同一份再跑输出 `no_changes` 并退出 0。
- 逐条验收：必填字段（`title/summary/url/source/section/tag/publishedAt`）、`section` 三选一、主链接 `curl -L` 只收 200/301/302/303/307/308、按 URL（归一化去跟踪参数/尾斜杠）与标题（去标点空白）对照 `data.json` 与 `notes.md` 去重，批内也去重。
- `section` → 看板 `topic` 映射：`AI 工具与信息差`→`AI工具`、`社媒爆款选题`→`爆款选题`、`科技热点`→`科技热点`（页面筛选按 `cat=hot` + 这三个 `topic` 精确匹配，写成别名会被宽容收录并提示）。
- 合入：`data.json` 原地追加 `hot-NN`（编号从现有最大号递增，保留 `extraTabs` 等全部键）、同步 `public/hotspots.json`、`notes.md` 追加并清 7 天前旧行，再 `build.py`（默认再 `./deploy.sh`，`--no-deploy` 可跳过）。
- 其它开关：`--source <json>` 读本地文件、`--root/--notes` 改路径（测试用副本目录）、`--force` 忽略 `generatedAt` 去重、`--no-url-check` 跳过验活、`--json` 只输出汇总。末行固定是一行 JSON（`status`：`merged` / `dry_run` / `no_changes` / `empty_feed` / `nothing_accepted` / `build_failed` / `deploy_failed` / `error`）。
- 被拒条目不会重试：看输出里的 `rejected[].reason`，要收就改抓取端重推一个新 `generatedAt`。

## 更新数据（每次只要一条命令）

```bash
cd work/mr7-dashboard
./deploy.sh "说明文字"     # 构建 → 私人数据进 KV → 提交推送 → 等 Pages → 线上实测
```

`deploy.sh` 会依次：
1. `python3 build.py` —— 公开部分内嵌进 `index.html`，并写 `public/feed.json`（`meta.generated_at` 取最新条目时间）。
2. `python3 sync_private.py` —— 把资产 / 演唱会 / 任务 / 档期 / 演唱会条目 PUT 到 Worker `/private`（缺口令文件就跳过并提示）。
3. `git add -A` + commit + push `main`。
4. 等 `pages/builds/latest` 的 commit 变成本地 HEAD 的 `built`。
5. 实测：`panel.l37.loc.cc` 上公开文件 200、`/data.json` `/public/assets.json` `/public/concerts.json` 必须 404、`api.l37.loc.cc/private` 与 `/notes` 无 token 必须 401、线上 `index.html` 与本地字节一致。

## 目录

```
dashboard/
├── index.html        ← 页面（样式与脚本内联，含公开兜底数据）
├── data.json         ← 本地全量源：条目 / 价格 / 任务 / 演唱会（gitignore，不进仓库）
├── public/
│   ├── feed.json     ← build.py 生成的公开数据（页面优先读它）
│   ├── hotspots.json / prices.json / macro.json
│   ├── assets.json   ← 资产清单源（gitignore）
│   └── concerts.json ← 演唱会导出（gitignore）
├── build.py          ← 公开部分内嵌 + public/feed.json
├── merge_watch_feed.py ← 热点中转仓 latest.json → 验收 → 合入 → build/deploy
├── sync_private.py   ← 私人数据 → Worker /private（带 X-Service-Key）
├── fetch_macro.py    ← 抓 6 个标的近 1 年日线 → public/macro.json
├── scripts/
│   └── macro_daily.sh ← Actions 每天跑的抓取+提交脚本（私有数据闸门，只提交公开文件）
├── .github/workflows/
│   └── macro-daily.yml← 每日 UTC 00:00（北京 08:00）触发，只负责调脚本
├── deploy.sh         ← 一键发布 + 线上实测
├── CNAME             ← panel.l37.loc.cc（GitHub Pages 自定义域名，别删）
├── .notes-service.key← 本机脚本口令（600，gitignore）
└── .gitignore
```

## 资产与价格（💳 资产与价格，解锁后可见）

九项资产（域名 / VPS 与云 / 设备 / 软件与服务）在 `public/assets.json` 的 `assets[]`（本地源，不进仓库）；解锁后页面从 Worker `/private` 拉取。

字段（给定时任务和 P7 直接改）：

| 字段 | 说明 |
| --- | --- |
| `id` | 唯一标识，页面备注以 `asset:<id>` 存进 KV |
| `name` / `spec` | 名称 / 规格说明 |
| `cat` | `domain` / `cloud` / `device` / `software` |
| `price` / `cycle` | 价格文本（如 `¥0`、`自有`、`既有账单`）/ 计费周期 |
| `amountMonthly` | 折算成每月人民币的数额；`null` 表示按既有账单、不并入统计 |
| `status` | `running` / `available` / `reviewing` / `pending` / `frozen` |
| `statusText` | 页面显示的状态文案（可自定义，如「审核中」） |
| `appliedDate` / `maintDate` | 申请（入手）日期 / 最近维护日期，`YYYY-MM-DD` |
| `remindDate` | 下次维护/续费提醒日，已过标红、7 天内标黄 |
| `maintenanceNote` | 维护提醒正文 |
| `note` | 页面「✏️ 编辑」里的备注（可空；只属于这项资产） |
| `urgency` | `high` 时整行高亮并进「需跟进」 |

### 在网页上新增 / 编辑

- 解锁后右上「＋ 新增资产」：加一条全新资产；每行「✏️ 编辑」：改名称、规格、分类、价格、计费周期、折算月费、状态与状态文案、申请 / 维护 / 提醒日期、关注级别、维护提醒内容、备注、标签。
- 改动存 Cloudflare KV（复用 `/notes`，要登录会话）：`asset_edit:<id>` 覆盖内置项，`asset_custom:<id>` 是页面新增项。
- 渲染顺序：`/private` 里的 `assets` 基线 → KV 覆盖 → KV 新增；内置项点「↺ 还原」回默认，新增项点「删除」从云端和本机一起删。
- KV 不可用时退 `localStorage`（键 `mr7-asset-overlay-v1`），下次联网打开自动补推。
- 行内「📝 备注 / 跟进」仍是 `asset:<id>`（给 P7 巡检看）。定时任务 `📝-看板待办与备注跟进` 只认 `todo` / `A`，资产编辑数据存成 `note`，不会唤醒主 Agent。

## 宏观趋势（📈 宏观横向趋势）

六个标的同轴对比：美元指数 DXY、WTI 原油、比特币、标普 500、上证指数、USD/CNY。

- 数据：`fetch_macro.py` 走 Yahoo Finance Chart API v8（免 API Key），近 1 年日线，输出 `public/macro.json`。
- **自动更新（2026-12-12 起）**：GitHub Actions 工作流 `.github/workflows/macro-daily.yml` 每天 UTC 00:00（北京 08:00）跑 `scripts/macro_daily.sh`，抓完只提交公开文件 `public/macro.json` 并推送，Pages 自动重建上线。零额度、不经过 P7。本机定时任务 `📈-宏观数据每日更新` 已暂停，只作手动补跑用。
- 脚本改动直接改 `scripts/macro_daily.sh` 正常 push；**工作流文件 `.github/workflows/*.yml` 改不了**——Pickle 的 GitHub App 没有 `workflows` 权限，只能在 GitHub 网页编辑器里改（见 DEPLOY.md）。
- 切换窗口 7 / 30 / 90 天 / 1 年，以窗口起点为 0% 归一化；「显示交易量」看放量倍数（外汇与美元指数无公开成交量，如实留空）。
- 图表库 `public/vendor/echarts.min.js`（本地文件，不发外部请求）。

```bash
python3 fetch_macro.py && ./deploy.sh "宏观数据更新"
```

## 资讯流：筛选、三种布局与右侧详情

**筛选条（主行）**：`分类 ▾`（多选弹层，两列网格带条数：AI工具 / 爆款选题 / 科技热点 / 数码神价 / 破发 / 羊毛 / 行情·静默 / 演唱会；锁定时不出现演唱会）· `时间 ▾`（全部 / 24 小时内 / 7 天内 / 30 天内）· `排序 ▾`（最新在前 / 最早在前 / 按大类分组）· `🎛️ 高级筛选` · `🔵 未读` · `🚫 屏蔽词` · 搜索框。

- `🎛️ 高级筛选` 展开第二层：**来源类型**（全网热点 / 数码神价 / 演唱会，多选）· **初筛评级**（值得拥有 / 可以选择 / 不推荐）· **状态**（有备注 / 待P7执行）+「↺ 重置筛选」。
- 分类是**多选**：选多个＝取并集；`清空` 回到全部。

**布局**：默认 `☰ 列表`（一行：未读点 + 分类徽章 + 标题 + 一句摘要 + 来源·主题 + 时间 + 🚫/🙈/↗）；`▦ 2 列` / `▦ 3 列` 是完整卡片。手动切过布局会记住（`layout` + `chosen` 存 localStorage/KV，没手动选过不会被旧默认值带回 2 列）。

**右侧详情抽屉**：列表里点一行、卡片里点任意非交互区域（链接 / 按钮 / 标签 / A·B·C / 备注除外）都会选中并打开抽屉，内容长时整条抽屉滚动，底部「打开原帖」工具条吸底、不留空白。宽屏常驻右侧栏，窄屏带遮罩滑出；`×`、Esc 关闭，↑/↓ 翻条目。

备注与 A/B/C 都写同一套 Cloudflare KV（`/notes`），换布局或换设备一致；锁定状态下只显示「🔒 解锁后可写」。

## 本地实测（`scripts/test_p0_1_t1.py`）

P0-1 菜单 / T1 圈子 / 401 锁定的自动化回归：

```bash
python3 -m pip install playwright && python3 -m playwright install chromium   # 只需一次
python3 scripts/test_p0_1_t1.py                      # 自动以仓库根为站点根，截图写到系统临时目录
python3 scripts/test_p0_1_t1.py --shots /tmp/shots   # 指定截图目录
```

- 全部本地：`api.l37.loc.cc` 与 `room.l37.loc.cc` 都在脚本里 stub（含 `401` 模拟与「响应延迟」），不连生产、不需要 PIN。
- 解锁态用**假 token**（`localStorage` 的 `mr7-auth-v1`）+ 标注 `TEST-ONLY` 的假私有数据，走真实的 `bootAuth()` 路径；脚本里没有任何真实 PIN / 账号 / 私人内容。
- 11 段、215 项断言：未解锁桌面 + 筛选回归、未解锁窄屏（含「我的」二级锁定态）、解锁态（圈子/公告/我的各页 + 身份夹具）、401 回归、**锁定竞态（手动锁定后晚到的 `/notes` 200 不得写回）**、**圈子不可信字段 XSS 转义（含变更记录 icon）**、**手机端「我的」二级导航**、**资讯流真实分类/排序/屏蔽词**、**晚到 `/private` 不得把 `PRIV` 放回内存**、**锁定 + 快速重新解锁后迟到的写响应不得覆盖 `NOTES`/DOM**、**锁定前排队的写请求必须直接作废（服务端 stub 收到的写请求数不增加）**。全绿时退出码 0。
- 两段竞态的「服务器慢」用页面内 `fetch` 包装器（`window.__delay`）实现，不阻塞测试进程，所以能在响应在途时真的点锁定 / 解锁；`PRIV` 那条在测试副本里加一个只读探针（`window.__testPriv`），产品文件一行不改。
- XSS 那一段不改产品文件：脚本复制一份站点根，只把圈子 mock 的字段换成攻击载荷再跑同一套渲染代码；载荷只写 `window.__xss` 计数，不发请求。

## 本地打开

- 双击 `index.html`：用页面内嵌的**公开**数据渲染（`file://` 下 fetch 被拦，私人模块本来也不该在本地文件里出现）。
- 想走 HTTP：`cd work/mr7-dashboard && python3 -m http.server 8080`，打开 http://localhost:8080 （本地源是 `public/feed.json`）。

## 数据结构

- `meta`：标题、生成时间、口径说明；`build.py` 发布时会把 `generated_at` 改成最新条目时间（页面顶部「数据同步」也取这个）。
- `tasks[]`：5 个定时盯梢任务的状态、排程、最近/下次运行、最近结果、收录数（**私人**）。
- `items[]`：`cat` 取 `hot`（热点）/ `concert`（演唱会，**私人**）/ `deal`（数码）；`date` 用 `2026-12-08T22:05:00+08:00` 或 `2026-12-07` 都行；`price` 可带 `now / list / channel / unit`；`tier` 是初筛评级。
- `prices[]`：`official` 发售价 + `current` 当前最低价 + `series[]`（`points: [[日期, 价格], …]`）。
- `concerts[]`：两个演唱会盯梢的范围、状态、已核实事实、时间线（**私人**）。
- `public/assets.json`：`meta` + `assets[]`（**私人**，字段见上）。

## 每次盯梢后怎么追加

1. 新条目 `push` 进 `data.json` 的 `items`（`id` 不要重复）。
2. 价格有变化就 `push` 一个点进对应产品的 `series[].points`，并更新 `current / current_date`。
3. 更新对应 `tasks[]` 的 `last_run / next_run / last_result` 和 `meta.generatedAt`。
4. `./deploy.sh "说明"`（它会自动 build + 同步私人数据 + 推送 + 实测）。

> 数据全部来自本地定时任务的真实记录（`scheduled-actions/*/notes.md`、`runs/`、`state/`）；不要写入没有出处的价格或条目。

## 注意

- 这个仓库是公开的：`index.html`、`public/feed.json` 里**不得**出现手机号、地址、账号、IP、卡号、Token、PIN。
- 私人数据只放本地（gitignore）与 Cloudflare KV；`data.json`、`public/assets.json`、`public/concerts.json`、`.notes-service.key` 永远不要 `git add -f`。
- 历史遗留：2026-12-11 之前的旧提交里仍带过当时的 `data.json` / `public/assets.json` / `public/concerts.json`（含当时的任务、演唱会、资产数据）。要彻底清掉需要重写 git 历史 + force push，属于用户拍板的事，没做。
- 页面默认无外部请求（字体用系统字体、图表本地），断网也能开。
