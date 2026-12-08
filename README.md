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
├── build.py     ← 把 data.json 内嵌进 index.html，保证双击本地打开也能看
└── README.md
```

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
