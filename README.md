# MR.7 数据看板

**线上地址（已上线）：https://laydr3am37.github.io/replicas-test/**

纯静态看板：`index.html` + `data.json`，无后端、无外部依赖（图表是手写 SVG），托管在 GitHub Pages，永久免费。

## 更新数据（每次只要两步）

```bash
cd work/mr7-dashboard
python3 build.py            # 把新 data.json 内嵌进 index.html
./deploy.sh                 # 提交并推到 GitHub，Pages 自动重建（约 30–60 秒）
```

```
dashboard/
├── index.html   ← 页面（样式与脚本都内联，另含一份内嵌兜底数据）
├── data.json    ← 唯一数据源：条目、价格、任务状态、演唱会进展
├── public/assets.json ← 资产与价格清单（设备 / 域名 / VPS / 软件），单独一文件
├── fetch_macro.py ← 抓 6 个标的近 1 年日线（收盘价 + 成交量）→ public/macro.json
├── build.py     ← 把 data.json、public/macro.json、public/assets.json 内嵌进 index.html，保证双击本地打开也能看
└── README.md
```

## 资产与价格（💳 资产与价格）

九项资产（域名 / VPS 与云 / 设备 / 软件与服务）的状态、价格与计费、申请日期、维护提醒都在 `public/assets.json` 的 `assets[]` 里；页面顶部分类筛选可切，KPI 看跟踪总数、在运行数、月度·年度固定支出、待处理与维护提醒数。

字段（给定时任务和 P7 直接改）：

| 字段 | 说明 |
| --- | --- |
| `id` | 唯一标识，页面备注以 `asset:<id>` 存进 KV |
| `name` / `spec` | 名称 / 规格说明 |
| `cat` | `domain` / `cloud` / `device` / `software` |
| `price` / `cycle` | 价格文本（如 `¥0`、`自有`、`既有账单`）/ 计费周期 |
| `amountMonthly` | 折算成每月人民币的数额，用来算固定支出；填 `null` 表示按既有账单、不并入统计 |
| `status` | `running` / `available` / `reviewing` / `pending` / `frozen` |
| `statusText` | 页面显示的状态文案（可自定义，如「审核中」） |
| `appliedDate` / `maintDate` | 申请（入手）日期 / 最近维护日期，`YYYY-MM-DD` |
| `remindDate` | 下次维护/续费提醒日，已过标红、7 天内标黄 |
| `maintenanceNote` | 维护提醒正文 |
| `note` | 页面「✏️ 编辑」里的备注（可空；只属于这项资产） |
| `urgency` | `high` 时整行高亮并进「需跟进」 |

改完必须跑一次 `python3 build.py` 再 `./deploy.sh`（`build.py` 会把它内嵌进 `index.html`，`file://` 打开也不丢数据）。

### 在网页上新增 / 编辑（2026-12-10 上线）

- 右上「＋ 新增资产」：加一条全新资产；每行「✏️ 编辑」：改名称、规格、分类、价格、计费周期、折算月费、状态与状态文案、申请 / 维护 / 提醒日期、关注级别、维护提醒内容、备注、标签。
- 改动存 Cloudflare KV（复用备注后端 `/notes`，不需要改 Worker）：
  - `asset_edit:<id>` —— 覆盖 `assets.json` 里同 id 的那一项（整条 JSON）；
  - `asset_custom:<id>` —— 页面新增的整条资产。
- 页面渲染顺序：`assets.json` 基线 → KV 覆盖 → KV 新增；`assets.json` 仍是默认值，页面上改过的内置项点「↺ 还原」即回到默认；新增项点「删除」从云端和本机一起删。
- KV 不可用时自动退 `localStorage`（键 `mr7-asset-overlay-v1`），下次联网打开会自动补推上去。
- 行内「📝 备注 / 跟进」仍是 `asset:<id>`（给 P7 巡检看），与编辑数据互不影响；定时任务 `📝-看板待办与备注跟进` 只认 `todo` / `A`，资产编辑数据存成 `note`，不会唤醍主 Agent。

> 这份文件是公开的：不写账号、邮箱、手机号、IP、卡号；阿里云只写「2 ECS + RDS/Redis + 2 OSS」，不写主账号。

## 宏观趋势（📈 宏观横向趋势）

六个标的同轴对比：美元指数 DXY、WTI 原油、比特币、标普 500、上证指数、USD/CNY。

- 数据：`fetch_macro.py` 走 Yahoo Finance Chart API v8（免 API Key），近 1 年日线，输出 `public/macro.json`。
- 切换窗口 7 天 / 30 天（默认）/ 90 天 / 1 年，以窗口起点为 0% 归一化，不同量纲可直接比强弱。
- 勾选「显示交易量（换手频率）」后，下方出现成交量柱：柱高＝当日成交量 ÷ 该标的近 30 日均量（放量倍数）。
  外汇（CNY=X）和美元指数（DX-Y.NYB）在公开源没有成交量，如实留 null，图里标「无公开成交量」。
- 图表库 ECharts 放在 `public/vendor/echarts.min.js`（本地文件，不发外部请求，断网也能开）。

更新宏观数据：

```bash
cd work/mr7-dashboard
python3 fetch_macro.py      # 抓最新 1 年日线 → public/macro.json（约 40 秒，逐个请求防限流）
python3 build.py            # 内嵌到 index.html
./deploy.sh                 # 推送上线
```

`fetch_macro.py --check` 只抓取不落盘。抓取失败会退避重试并换 query1/query2 入口；仍失败则不写文件（不会用旧数据冒充新数据）。

## 资讯流：三种布局与右侧详情

- `☰ 列表`：一行只放「未读点 + 分类/主题徽章 + 标题 + 一句摘要 + 来源·主题 + 时间 + 🚫/🙈/↗」；A/B/C 决策与备注不在行里，已选过决策的只显示一个小字母（`A`/`B`/`C`），写过备注的显示 `📝`。点这一行（标题也算）＝选中 + 标已读 + 打开右侧详情抽屉。
- 右侧详情抽屉：分类徽章、完整标题、来源·日期时间、完整摘要、标签、`决策 A · 由P7完成 / B · 我自己完成 / C · 不要`、`备注 / 跟进` 编辑器，底部固定一条「打开原帖 ↗」（新标签页）+ 标已读/未读、🙈 隐藏、🚫 屏蔽，以及 ↑ 上一条 / ↓ 下一条。宽屏（≥1240px）是常驻右侧栏，窄屏是带遮罩的滑出抽屉；`×`、Esc 关闭，↑/↓ 翻条目。
- `▦ 2 列` / `▦ 3 列`：完整卡片，标题直达原帖、`🔗 原帖 ↗` 与行内 A/B/C + 备注照旧（这里的标题是链接，点标题开原帖而不是详情）。

列表行与详情里的 A/B/C、备注都写同一套 Cloudflare KV（`/notes`），换布局或换设备后一致。

## 本地打开

- 直接双击 `index.html`：用页面内嵌数据渲染（`file://` 下 fetch 会被浏览器拦，脚本已处理）。
- 想让它读 `data.json`：`cd dashboard && python3 -m http.server 8080`，打开 http://localhost:8080 。

改了 `data.json` 之后一定要跑一次：

```bash
python3 dashboard/build.py
```

否则页面仍显示旧的内嵌数据（仅影响 `file://` 打开，走 HTTP 时始终读最新 `data.json`）。

## 部署（二选一，都免费）

**GitHub Pages**

```bash
gh repo create mr7-dashboard --public --source dashboard --push   # 或先建仓再 git push
gh api -X POST repos/{owner}/mr7-dashboard/pages -f 'source[branch]=main' -f 'source[path]=/'
```

网址是 `https://<用户名>.github.io/mr7-dashboard/`。

**Cloudflare Pages**

```bash
npx wrangler pages deploy dashboard --project-name mr7-dashboard
```

网址是 `https://mr7-dashboard.pages.dev/`。

## 数据结构

- `meta`：标题、生成时间、口径说明。
- `tasks[]`：5 个定时盯梢任务的状态、排程、最近/下次运行、最近结果、收录数。
- `items[]`：`cat` 取 `hot`（热点）/ `concert`（演唱会）/ `deal`（数码）。`date` 用 `2026-12-08T22:05:00+08:00` 或 `2026-12-07` 都行；`price` 可带 `now / list / channel / unit`。
- `prices[]`：`official` 发售价 + `current` 当前最低价 + `series[]`（`points: [[日期, 价格], …]`），点一多会自动连成折线；同一天多个渠道价用 `steps[]`。
- `concerts[]`：两个演唱会盯梢的范围、状态、已核实事实、时间线。
- `public/assets.json`：`meta` + `assets[]`，资产与价格清单（字段见上一节），与 `data.json` 分开，避免多人/多任务改同一文件时冲突。

## 每次盯梢后怎么追加

1. 新条目 `push` 进 `items`（`id` 不要重复）。
2. 价格有变化就 `push` 一个点进对应产品的 `series[].points`，并更新 `current / current_date`。
3. 更新对应 `tasks[]` 的 `last_run / next_run / last_result` 和 `meta.generated_at`。
4. `python3 dashboard/build.py`，提交并推送。

> 数据全部来自本地定时任务的真实记录（`scheduled-actions/*/notes.md`、`runs/`、`state/`）；不要写入没有出处的价格或条目。

## 注意

- 这个目录是要挂到公网（`*.github.io` / `*.pages.dev`）的，**手机号、地址、账号一律脱敏**，只留 `+86 157****8375` 这种形式；应急联系人也只写称呼。
- 预览图：`preview.png`（资讯流首页，1440×950）。
- 页面无任何外部请求（字体用系统字体、图表手写 SVG），断网也能开。
