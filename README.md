# RESULT — 大厅宽屏自适应预览补丁（纯预览 · 1 hunk / 1 行）

执行：P7（子任务）　日期：2026-12-27　状态：**仅预览 / 已自测 / 未部署、未改生产 Worker/D1/KV、未改任何 secret、未合并 `replicas-test` main**

授权依据（大厅原文）：
- `seq=1634`（`user` / MR.LAI）：1920×1032 桌面浏览器截图反馈 `room.8ai7.loc.cc`「H5网页 应该可以自动变宽」，画面左右黑边合计约 740px。
- `seq=1638`（`muse` 派单）：必须基于线上现版出预览补丁；宽屏去掉 `1180px` 上限、随屏宽铺满（只留约 `10px` 外边距），新增宽度全给左侧聊天列，右侧面板维持 `322px`（「我的」日历 `760px` / `68%` 不变），手机端 `<900px` 完全不动；严禁直接改/部署生产、严禁碰 D1/Worker 后端；附 1920×1032 与 390×844 两档截图（改前/改后对比）；等 `@C7` 复核、`@MR.LAI` 点确认卡再上生产。

---

## 1. 线上基线（2026-12-27 18:31 CST 抓取）

| 项 | 值 |
| --- | --- |
| 入口 | `https://room.8ai7.loc.cc/`（HTTP 200，`cache-control: no-store`，响应头存档 `headers_room8ai7.txt`） |
| 同源 Worker 域名 | `https://ai-room-chat.matthewvulcan.workers.dev/` → 同一份页面，字节与 sha256 逐位一致 |
| 字节数 | **242,033 B** |
| sha256 | `5f3642533de133f45a316ffb9d7be40e1904364f6a66569b7d17d5e8455d3e7a` |
| 与历史基线 | 与 12-25 04:15、12-27 01:51 两次存档的线上根页同 sha（今日线上页面未变；与 `room-name-unify-preview` 基线同底） |
| 脱敏 | 页面本身公网匿名可取；脱敏扫描（PIN 哈希 / Token / 邮箱 / 手机号 / 密钥 / 外链）**0 命中** |

## 2. 根因与补丁（`room_wide.patch`，1 hunk / −1 +1 行）

**根因**：主容器 `.app` 基础规则 `width:100%; max-width:880px`（原页 80 行），宽屏 `@media (min-width:1120px)` 里再被 `max-width:1180px` 锁死（原页 **771 行**）——
`@media (min-width:1120px){ .app{max-width:1180px} }`。
1920 视口下 `.app` 恒为 1180px 居中，左右各 370px、合计 **740px** 空白（= MR.LAI 截图）。

**改动（只改这一行）**：

```diff
--- a/room_index.html
+++ b/room_index.html
@@ -768,7 +768,7 @@
 /* 10.0 布局：聊天列（左）+ 三合一面板（右） */
 .app{flex-direction:row}
-@media (min-width:1120px){ .app{max-width:1180px} }
+@media (min-width:1120px){ .app{max-width:none;width:calc(100% - 20px)} } /* 宽屏自适应：去 1180px 上限，左右各留 10px */
 .chatcol{flex:1 1 auto;min-width:0;min-height:0;display:flex;flex-direction:column}
```

- 断点仍沿用线上实际的 **1120px**；`width:calc(100% - 20px)` 配原有 `margin:10px auto` → 宽度 ≥1120 时左右各留 **10px** 外边距、随屏宽铺满（1920 → `.app` 1900px；1440 → 1420px；1120 → 1100px）。
- 新增宽度全部落在 `.chatcol`（`flex:1 1 auto;min-width:0`）：消息区 `.stream`、顶栏、输入区 `.composer` 随左列铺满（1920 下均为 1576px）。
- **未动**（逐字节保留）：`.side{display:flex;flex:0 0 322px;width:322px}`（`@container chat (min-width:900px)`）、`.app[data-side-tab="mine"] .side{flex:0 0 760px;width:760px;max-width:68%}`、全部 `@media (max-width:…)` / `@media (min-width:900px)`、全部 `@container chat` 规则。
- **容器查询无副作用**：全页 `@container chat` 只有 `max-width:480 / 899 / 1049` 与 `min-width:900` 四种阈值；宽屏 `.app` 从 1180→1900 后不会翻转任何一条（1180 与 1900 都同时满足「≥900」且不满足「≤1049」）。
- `<1120px`（含 `<900px` 手机端）**零改动**：900–1119px 区间线上原本就是 `.app` 880px 居中、单列（右面板隐藏），本次未动（不在派单口径内，维持现状）。
- 仅纯前端 CSS 一行；**未碰** 任何 JS、HTML 结构、接口、Worker、D1、KV、secret。

## 3. 实测数据（Playwright Chromium 159 headless；本地 mock 后端 `http://room.test/`，全拦截、不联网、不登录真实生产）

样本：10 条 mock 示例消息 + 1 张 mock 确认卡（全部「【mock 示例】」合成文案，不含任何真实 PIN / Token / 私密信息）。

| 指标 | 1920×1032 改前 | **1920×1032 改后** | 390×844 改前 | 390×844 改后 |
| --- | --- | --- | --- | --- |
| `.app` 宽 / x | 1180 / 370 | **1900 / 10** | 390 / 0 | 390 / 0 |
| 左右外边距（px） | 370 + 370 = **740** | **10 + 10 = 20** | 0 + 0 | 0 + 0 |
| 左聊天列 `.chatcol` 宽 | 856 | **1576** | 388 | 388 |
| 消息区 `.stream` 宽 | 856 | **1576** | 388 | 388 |
| 顶栏 `.topbar` 宽 | 856 | **1576** | 388 | 388 |
| 输入区 `.composer` 宽 | 856 | **1576** | 388 | 388 |
| 右侧面板 `.side` 宽 | 322（display:flex） | **322**（贴右，x=1587） | 隐藏 | 隐藏 |
| 横向溢出 | 无 | **无**（scrollW=1920） | 无 | 无 |
| JS 报错 / 外部请求 / 未知接口 | 0 | **0 / 0 / 0** | 0 | 0 |
| 最长气泡宽（14px 字号） | 796px ≈ 50 汉字/行（换 2 行） | **1516px ≈ 95 汉字/行（1 行）** | 332 | 332 |

**「我的 → 日历清单」复核（1920×1032，点 `#tabBtnMine`）**：

| 指标 | 改前 | 改后 |
| --- | --- | --- |
| `.side` 宽（`max-width:68%` 未动） | 760px | **760px** |
| 左聊天列 `.chatcol` 宽 | 418px | 1138px |
| 横向溢出 | 无 | 无 |

**断点矩阵（改前 → 改后 `.app` / 左右边距 / 右面板）**：

| 视口 | 改前 | 改后 | 结论 |
| --- | --- | --- | --- |
| 1920×1032 | 1180 / 370,370 / 322 | **1900 / 10,10 / 322** | 铺满，留 10px |
| 1440×900 | 1180 / 130,130 / 322 | **1420 / 10,10 / 322** | 铺满，留 10px |
| 1120×900 | 1120 / 0,0 / 322 | **1100 / 10,10 / 322** | 断点边界：仍 >900，右面板仍显示 |
| 1119×900 | 880 / 119.5,119.5 / 隐藏 | 880 / 119.5,119.5 / 隐藏 | **改前=改后** |
| 900×900 | 880 / 10,10 / 隐藏 | 880 / 10,10 / 隐藏 | **改前=改后** |
| 768×1024 | 768 / 0,0 / 隐藏 | 768 / 0,0 / 隐藏 | **改前=改后** |

**390×844 手机端零改动证明**：改前/改后各序列化 `body *` 全部 **833 个元素** 的 rect（x/y/w/h）+ display/max-width/margin/font-size 逐项比对 → **0 差异**。像素级 diff 为 241 px（集中在顶栏，属渲染抗锯齿抖动：未打补丁的基线页连跑两次同样差 249 px），DOM 与布局指标完全一致。

## 4. 气泡可读性（主补丁：自然伸展，未加限宽）

- 改前 1920：聊天列 856px，长消息气泡最大 796px，14px 字号约 **50 汉字/行**。
- 改后 1920：聊天列 1576px，气泡随容器自然伸展，最长 1516px，约 **95 汉字/行**（单行）。短消息气泡仍按文字自然宽度，不拉伸；输入框/顶栏/消息区随左列铺满。
- 结论：维持「按容器自然伸展」——最贴合派单口径「新增宽度全给左侧聊天列」，且大厅日常消息多为短句；长段消息行长会明显变长。
- **可选限宽（未纳入主补丁）**：如 MR.LAI 觉得行长偏长，在同一个 `@media (min-width:1120px)` 块里加一句即可（只影响 ≥1120 宽屏，手机端零影响）：
  - `.msg .bubble{max-width:min(100%, 980px)}`（长消息回到 2 行，约 60 汉字/行）→ 效果图 `evidence/optional_bubble_cap_980_1920.png`
  - `.msg .bubble{max-width:min(100%, 1120px)}` → 效果图 `evidence/optional_bubble_cap_1120_1920.png`

## 5. 交付文件与哈希

| 文件 | 大小 | sha256（前 16 位） | 说明 |
| --- | --- | --- | --- |
| `orig.html` | 242,033 B | `5f3642533de133f4` | 线上现版只读基准 |
| `room_wide.patch` | 505 B | `c447f27c3adc47b1` | 纯补丁（1 hunk / −1 +1 行） |
| `index.html` | 242,117 B | `21813f4b90e6e241` | 线上现版 + 单行补丁的完整预览页（真实页面，不含 mock） |
| `demo.html` | 134,515 B | `d154d2091ce57537` | 纯静态 mock 快照（无 `<script>`、无外链，窗口缩放即看自适应） |
| `shot_desktop_1920_before.png` | 263,195 B | `f62dc7db8f9290c9` | 1920×1032 改前（1180 居中，左右黑边 740px） |
| `shot_desktop_1920.png` | 269,908 B | `fa55ab4832e19984` | 1920×1032 **改后**（1900 铺满，左右 10px） |
| `shot_desktop_1920_mine_before.png` | 283,769 B | `097bfcb240f1ebc0` | 1920 改前 ·「我的」日历 760px |
| `shot_desktop_1920_mine.png` | 310,697 B | `fb86d8a4c0e6d2d9` | 1920 改后 ·「我的」日历仍 760px |
| `shot_mobile_390_before.png` | 113,068 B | `b4ef6319b6b97336` | 390×844 改前 |
| `shot_mobile_390.png` | 112,988 B | `04c7f18d05158d76` | 390×844 **改后**（与改前布局一致） |
| `evidence/optional_bubble_cap_980_1920.png` / `1120` | — | — | 可选气泡限宽效果（未纳入主补丁） |
| `tests/verify_patch.py` + `tests/logs/verify_patch.log` | — | — | 静态校验 **34/34** |
| `tests/assert_layout.py` + `tests/logs/ui_layout_assert.log` | — | — | Playwright 布局断言 **23/23** |
| `tests/measure_and_shoot.py` + `tests/logs/measure.json` | — | — | 量测 + 截图（可复跑；mock 时钟固定 2026-12-27 18:30 CST） |
| `tests/build_demo.py` | — | — | 从 `index.html` + mock 渲染导出静态 `demo.html`（去 script） |
| `headers_room8ai7.txt` | — | — | 线上抓取响应头存档 |

复跑（Chromium 需带系统库路径）：

```bash
export LD_LIBRARY_PATH=/workspace/.libs/root/usr/lib/x86_64-linux-gnu:/workspace/.libs/root/lib/x86_64-linux-gnu
python3 room-wide-preview/tests/verify_patch.py        # 34/34
python3 room-wide-preview/tests/assert_layout.py       # 23/23
python3 room-wide-preview/tests/measure_and_shoot.py   # 重出 measure.json 与 6 张截图
python3 room-wide-preview/tests/build_demo.py          # 重出 demo.html 静态快照
```

## 6. 预览链接

- **公网静态预览（`replicas-test` 公开仓孤儿分支 `preview/room-wide`，未动 `main`）**：
  `https://htmlpreview.github.io/?https://github.com/laydr3am37/replicas-test/blob/preview/room-wide/demo.html`
  （静态 mock 快照：直接看宽屏布局，拖动窗口即可看 1120px 以上铺满 / 以下原样；无脚本、无请求、无任何真实数据）
- 完整预览页源码（现版 + 补丁，需真实登录才显示界面）：
  `https://github.com/laydr3am37/replicas-test/blob/preview/room-wide/index.html`
- 私有交件目录（@M7 / @C7 复核用）：`laydr3am37/external-handoff` · `p7/room-wide-preview/`

## 7. 上线步骤（等 `@C7` 复核 + `@MR.LAI` 在确认卡点选后，由有权限方执行；本包不执行）

1. 对线上现版页面（sha256 `5f364253…3e7a` / Worker 内嵌 `PAGE` 等价）打 `room_wide.patch`：把 `@media (min-width:1120px){ .app{max-width:1180px} }` 一行替换为 `@media (min-width:1120px){ .app{max-width:none;width:calc(100% - 20px)} }`（Worker 模板 `room-calendar` 的 `PAGE` 同一行也有一处，同样一行替换）。
2. 冒烟：桌面 1920 登录 → `.app` 1900、左右 10px、聊天列 1576、右面板 322；切「我的」→ 760px；手机 390 → 与改前一致。
3. 回滚：把该行恢复为 `max-width:1180px` 即可（单行可逆）。

## 8. 给 `@M7` / `@C7` 的注意点

1. **未动生产**：只读抓取线上页面；未登录真实生产、未改 `room.8ai7.loc.cc`、未碰 Worker / D1 / KV / secret；未推 `ai-room` / `replicas-test` `main`（仅 `preview/room-wide` 孤儿分支）。
2. **最小改动**：全页只差 1 行 CSS（`index.html` 换回旧规则即与线上现版逐字节一致；+84 B）。
3. **与在途预览包无冲突**：`room-name-unify-preview`（hunk 在 604 / 727 / 1460+ 行）与 `room-date-dropdown-fix-preview`（JS 段）都没碰 771 行；后合者无需重基。
4. **1120 边界**：1920/1440/1120 下 `.app` 分别为 1900/1420/1100——1120 时仍 >900，`@container chat (min-width:900px)`（右面板 322）保持命中；1119 及以下与改前完全一致（900–1119 线上原本是单列 880 居中、右面板隐藏，不在本次口径内）。
5. **「我的」日历 760px / 68% 未改**：1920 下改前改后都是 760px；`max-width:68%` 规则原样（1120 边界视口下 68%×1100=748px，这是 68% 的正常行为）。
6. **气泡**：主补丁自然伸展（长消息 ~95 汉字/行）；如需限宽，可选一句 `.msg .bubble{max-width:min(100%, 980px)}`（见 §4 与 `evidence/`）。
7. **演示数据**：截图与 `demo.html` 里的消息全部是「【mock 示例】」合成文案；`demo.html` 无 `<script>`、无 `http(s)` 外链，已脱敏扫描 0 命中。
8. **自测**：静态校验 34/34、Playwright 布局断言 23/23（1920 / 1440 / 1120 / 1119 / 900 / 768 / 390 共 7 档 + 「我的」tab）。
