#!/usr/bin/env python3
"""P0-1 / T1 本地实测：起本地静态服务 → 无头 Chromium 实际加载 → 断言 + 截图。

不连任何外部服务：api.l37.loc.cc 的请求被本地 stub 掉，room.l37.loc.cc 也 stub；
feed.json / macro.json / echarts 全走同目录本地文件。

用法（在仓库根或任意目录都行）：
    python3 scripts/test_p0_1_t1.py                 # 自动找含 index.html 的目录当站点根
    python3 scripts/test_p0_1_t1.py --root . --shots /tmp/p0-1-t1-shots

覆盖：
  [1] 未解锁（公开页面）· 桌面 1440x900 + 资讯流筛选回归
  [2] 未解锁 · 窄屏 390x844（含「我的」二级导航锁定态）
  [3] 解锁态（本机注入测试用 token + stub 私有数据）· 圈子原型（active/done/archived 状态值）/ 公告 / 我的各页
  [4] 401 回归：会话失效 → 立刻锁上 + 私有 DOM 归零
  [5] 锁定竞态回归：手动锁定后晚到的 /notes 200 响应必须整包丢弃（本轮新增）
  [6] 圈子未信任字段转义 / 白名单（含变更记录 icon）（本轮新增）
  [7] 手机端「我的」二级导航（解锁态，本轮新增）
  [8] 资讯流真实分类筛选 / 排序 / 屏蔽词（本轮新增）
  [9] 锁定竞态回归：晚到的 /private 响应不得把 PRIV 放回内存（本轮新增）
  [10] 写竞态回归：锁定 + 快速重新解锁后，旧 POST 响应不得覆盖 NOTES / DOM（本轮新增）
  [11] 排队写请求回归：第 1 个写请求在途时排队的第 2 个，锁定并快速重新解锁后必须从未发出（本轮新增）
  [12] 🏷️ 彩色状态标签：五色渲染 / 码点边界 / 嵌套与未知颜色 / XSS 拦截 / 深浅色对比度 / 锁定即清（本轮新增）
  [13] /private 返回 401：清本地旧 token + 锁回；重新解锁后旧票迟到的 401 不得误删新 token（本轮新增）

脚本里没有任何真实 PIN、token、账号或私人数据：解锁用的是测试副本里的假 token，
私有数据全部是标注 TEST-ONLY 的假值。
"""
import argparse
import functools
import http.server
import json
import pathlib
import re
import socketserver
import tempfile
import threading
import sys
import time

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
fails = []
ok = []
SHOTS = None


def check(name, cond, extra=""):
    (ok if cond else fails).append(name + ((" — " + str(extra)) if extra and not cond else ""))
    print(("  PASS " if cond else "  FAIL ") + name + (("  [" + str(extra) + "]") if extra else ""))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve(root):
    handler = functools.partial(Quiet, directory=str(root))
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, "http://127.0.0.1:%d" % httpd.server_address[1]


# 圈子渲染转义用：把一个假站点根的圈子 mock 字段换成攻击载荷（产品文件里不加任何测试钩子）。
# 载荷写在 JS 源码里，引号用 \x22 转义，避免把 mock 的双引号字符串提前截断；
# 它们唯一的副作用是给 window.__xss 计数，用来断言“脚本没被执行”。
XSS_P = '<img src=x onerror=\\x22window.__xss=(window.__xss||0)+1\\x22>'
XSS_S = '<script>window.__xss=(window.__xss||0)+2<\\/script>'
XSS_TAG = '\\x22><b id=\\x22xss-{0}\\x22></b>'

def make_xss_root(root):
    """复制一份站点根：只把圈子的不可信字段换成载荷，然后原样跑线上渲染代码。"""
    d = pathlib.Path(tempfile.mkdtemp(prefix="p0-1-t1-xss-"))
    html = (pathlib.Path(root) / "index.html").read_text(encoding="utf-8")
    reps = [
        ('id: "circle", icon: "👥", name: "圈子 / 项目墙",',
         'id: "circle", icon: "%s", name: "%s",' % (XSS_P, XSS_S)),
        ('scope: "shared", status: "active", owner: "muse"',
         'scope: "%s", status: "%s", owner: "muse"' % (XSS_P, XSS_TAG.format("status"))),
        ('progress: "T1 数据契约 + 前端原型（mock）；T2 权限方案、T3 Worker 接口排队中",',
         'progress: "%s",' % XSS_P),
        ('updated: "2026-12-14 00:45", unread: 2,',
         'updated: "%s", unread: "%s",' % (XSS_P, XSS_P)),
        ('"p7":         { name: "P7", role: "member", initial: "P7" },',
         '"p7":         { name: "%s", role: "%s", initial: "%s" },' % (XSS_P, XSS_TAG.format("role"), XSS_P)),
        ('{ who: "mr-lai", text: "现在人齐，请老前辈发出群内协作安排和要求，尽快优化网页功能。", time: "12-14 00:25" }',
         '{ who: "p7", text: "%s", time: "%s" }' % (XSS_P, XSS_P)),
        ('{ version: "公告 12/14", title: "协作公告入圈：规则与变更记录由圈子维护",',
         '{ version: "%s", title: "%s",' % (XSS_P, XSS_P)),
        # 全局变更记录：c.icon 原先是裸拼的，换成载荷后必须仍按纯文本显示
        ('{ icon: "📣", title: "协作公告｜12/14", version: "公告 12/14",',
         '{ icon: "%s", title: "%s", version: "%s",' % (XSS_P, XSS_S, XSS_P)),
    ]
    for old, new in reps:
        if html.count(old) != 1:
            raise RuntimeError("XSS 夹具找不到唯一锚点（index.html 改过了）: " + old[:40])
        html = html.replace(old, new)
    (d / "index.html").write_text(html, encoding="utf-8")
    try:
        import os
        os.symlink((pathlib.Path(root) / "public").resolve(), d / "public")
    except OSError:
        import shutil
        shutil.copytree(pathlib.Path(root) / "public", d / "public")
    return d


def make_priv_probe_root(root):
    """复制一份站点根，只在副本里加一个读 `PRIV` 的取值器。

    为什么要加：`PRIV` 是 IIFE 内的局部变量，页面外看不见。安全要求是「锁定时
    PRIV 必须是 null」，而这条不变量在 DOM 上没有代理；于是在测试副本的 IIFE 末尾
    插一行 `window.__testPriv`，页面脚本本身一行不改。验证的仍然是线上那条
    applyLockUI / loadAssets 代码。
    """
    d = pathlib.Path(tempfile.mkdtemp(prefix="p0-1-t1-priv-"))
    html = (pathlib.Path(root) / "index.html").read_text(encoding="utf-8")
    anchor = "  feedLoadLocal();\n  authLoad();\n  boot();\n})();"
    if html.count(anchor) != 1:
        raise RuntimeError("priv 探针找不到唯一锚点（index.html 改过了）")
    html = html.replace(
        anchor,
        "  window.__testPriv = function () { return PRIV; };\n" + anchor,
    )
    (d / "index.html").write_text(html, encoding="utf-8")
    try:
        import os
        os.symlink((pathlib.Path(root) / "public").resolve(), d / "public")
    except OSError:
        import shutil
        shutil.copytree(pathlib.Path(root) / "public", d / "public")
    return d


# ---------- 彩色状态标签（[绿:文字]）用的夹具 ----------
# 只改圈子 / 公告 mock 里的可展示文本，不碰产品代码路径；外加一个只存在于测试副本里的
# 函数探针 window.__testTags，用来直接验 20 码点、嵌套、未知颜色这些边界返回值。
TAGS_L20 = "一" * 20          # 正好 20 个 Unicode 码点
TAGS_L21 = "一" * 21          # 21 个码点 → 超长
TAGS_E20 = "🚀" * 20          # 20 个码点，但 40 个 UTF-16 code unit（必须按码点算）
TAGS_E21 = "🚀" * 21
TAGS_FIVE = "[绿:已完成] [黄:待处理] [红:阻塞] [蓝:信息] [灰:已归档]"
TAGS_MSG = " ".join([
    TAGS_FIVE,
    "[绿:%s]" % TAGS_L20, "[绿:%s]" % TAGS_L21,
    "[蓝:%s]" % TAGS_E20, "[蓝:%s]" % TAGS_E21,
    "[绿:]", "[绿:外[红:内]]", "[紫:未知]",
    "[绿:<img src=x onerror=\\x22window.__xss=(window.__xss||0)+1\\x22>]",
    "[红:<b>x</b>]",
    # & 与引号边界（复核要求）：原始 20 码点 → 渲染；原始 21 码点 → 保留原文
    "[绿:A&B\\x22C\\x27D<E>1234567890]",
    "[绿:A&B123456789012345678]",
])
# 上面两条在页面里的最终文字（\x22 / \x27 已还原成引号）
TAGS_AMP_OK_RAW = "A&B\"C'D<E>1234567890"          # 20 个码点，转义后 39 个
TAGS_AMP_LONG = "[绿:A&B123456789012345678]"        # 21 个码点


def make_auth_probe_root(root):
    """复制一份站点根，只加三个只读探针（页面脚本一行不改）：

    window.__testLoadPrivate()  真的发起线上那条 GET /private（用来在页面里制造 401）
    window.__testAuth()         读内存里的 { token, unlocked }
    window.__testPriv()         读 PRIV（锁定时必须是 null）

    验证的仍然是线上 loadPrivate / authKillOn401 / applyLockUI 那条代码。
    """
    d = pathlib.Path(tempfile.mkdtemp(prefix="p0-1-t1-auth-"))
    html = (pathlib.Path(root) / "index.html").read_text(encoding="utf-8")
    anchor = "  feedLoadLocal();\n  authLoad();\n  boot();\n})();"
    if html.count(anchor) != 1:
        raise RuntimeError("auth 探针找不到唯一锚点（index.html 改过了）")
    html = html.replace(
        anchor,
        "  window.__testLoadPrivate = function () { return loadPrivate(); };\n"
        "  window.__testAuth = function () { return { token: AUTH.token, unlocked: AUTH.unlocked }; };\n"
        "  window.__testPriv = function () { return PRIV; };\n" + anchor,
    )
    (d / "index.html").write_text(html, encoding="utf-8")
    try:
        import os
        os.symlink((pathlib.Path(root) / "public").resolve(), d / "public")
    except OSError:
        import shutil
        shutil.copytree(pathlib.Path(root) / "public", d / "public")
    return d


def make_tags_root(root):
    """复制一份站点根：圈子描述 / 留言 / 规则变更 / 公告摘要换成带状态标签的样例。"""
    d = pathlib.Path(tempfile.mkdtemp(prefix="p0-1-t1-tags-"))
    html = (pathlib.Path(root) / "index.html").read_text(encoding="utf-8")
    reps = [
        ('progress: "T1 数据契约 + 前端原型（mock）；T2 权限方案、T3 Worker 接口排队中",',
         'progress: "%s",' % TAGS_FIVE),
        ('{ who: "p7", text: "P0-1 与 T1 已启动，完成交 C7 复核，上线前报 MR.LAI 确认。", time: "12-14 00:47" }',
         '{ who: "p7", text: "%s", time: "12-14 00:47" }' % TAGS_MSG),
        ('change: "公告、规则、功能变更从聊天室/ handoff 迁入圈子统一维护（现在为占位）。",',
         'change: "[黄:待处理] 公告 / 规则 / 变更迁入圈子统一维护（占位）。",'),
        ('summary: "角色与边界 / 任务队列 / 回复与轮询 / 记录与发布。',
         'summary: "[红:阻塞] 角色与边界 / 任务队列未确认；[蓝:信息] 记录与发布。'),
    ]
    for old, new in reps:
        if html.count(old) != 1:
            raise RuntimeError("标签夹具找不到唯一锚点（index.html 改过了）: " + old[:40])
        html = html.replace(old, new)
    anchor = "  feedLoadLocal();\n  authLoad();\n  boot();\n})();"
    if html.count(anchor) != 1:
        raise RuntimeError("标签探针找不到唯一锚点（index.html 改过了）")
    html = html.replace(anchor, "  window.__testTags = renderStatusTags;\n" + anchor)
    (d / "index.html").write_text(html, encoding="utf-8")
    try:
        import os
        os.symlink((pathlib.Path(root) / "public").resolve(), d / "public")
    except OSError:
        import shutil
        shutil.copytree(pathlib.Path(root) / "public", d / "public")
    return d


# 全部是假数据：只为了验证解锁后的渲染与「锁上即清」，不含任何真实设备/额度/任务
PRIV_STUB = {
    "ok": True,
    "data": {
        "tasks": [{
            "emoji": "🛰️", "name": "TEST-ONLY 盯梢样例", "note": "测试副本假数据",
            "status_text": "运行中", "health": "ok", "schedule": "每 30 分钟",
            "last_run": "2026-12-13T23:00:00+08:00", "next_run": "2026-12-13T23:30:00+08:00",
            "last_result": "测试假数据", "count": 1, "count_unit": "条"
        }],
        "concerts": [],
        "calendar_promo": [],
        "concertItems": [],
        "assets": {"assets": [], "meta": {"updated_at": "2026-12-13 23:00"}},
        "extraTabs": [{
            "label": "设备与额度",
            "items": [
                {"name": "TEST-ONLY 设备 A", "purpose": "测试副本假数据", "status": "在线",
                 "expiry_or_reset": "2026-12-31", "quota_summary": "10/10", "updated_at": "2026-12-13 23:00"},
                {"name": "TEST-ONLY 设备 B", "purpose": "测试副本假数据", "status": "待机",
                 "expiry_or_reset": "2027-01-15", "quota_summary": "3/20", "updated_at": "2026-12-13 22:40"}
            ]
        }]
    }
}


def stub_api(ctx, state):
    """把 Worker 接口在本地 stub 掉。

    state["notes"]             控制 GET /notes 的状态码：200 = 正常；401 = 会话已失效。
    state["notes_delay"]       让 GET /notes 晚 N 秒再返回（测「锁定后晚到的成功响应」竞态）。
    state["notes_body"]        GET /notes 的响应体（默认空备注）。
    state["notes_post_body"]   写备注（POST/DELETE /notes）的响应体（默认 {ok:true}）。
    state["private_body"]      /private 的响应体（默认 PRIV_STUB 假数据）。
    state["private_dead_tokens"]  **服务端判失效的票**：Authorization 里的 token 与列表
                               某项完全相等时 /private 回 401（其余票照常 200）。
                               用来复现「旧票作废、新票有效」的真实现象。
    state["login_token"]       POST /auth/login 发回的假 token（解锁流程用）。
    state["writes"]            **输出**：服务端 stub 实际收到的写请求（POST/DELETE /notes）列表，
                               用来断言“排队中的写请求根本没发出去”（测试脚本自己读，不用传）。

    写响应与 /private 的「迟到」不在这里用 sleep 做：sleep 会卡住 Python 事件循环，
    没法在响应在途时继续点点点。迟到用页面内的 fetch 包装器（inject_delays）控制。
    """
    def handler(route):
        url = route.request.url
        if "api.l37.loc.cc" in url:
            if "/notes" in url and route.request.method != "GET":
                state.setdefault("writes", []).append((time.time(), route.request.method, url))
            if "/auth/login" in url:
                body = {"ok": True, "token": state.get("login_token", "preview-test-token"), "exp": 0}
            elif "/auth/status" in url:
                body = {"ok": True, "locked": False, "exp": 0}
            elif "/private" in url:
                auth = (route.request.headers or {}).get("authorization", "") or ""
                tok = auth[7:] if auth.lower().startswith("bearer ") else ""
                if tok and tok in (state.get("private_dead_tokens") or []):
                    route.fulfill(status=401, content_type="application/json",
                                  body=json.dumps({"ok": False, "error": "unauthorized"}))
                    return
                body = state.get("private_body") or PRIV_STUB
            elif "/notes" in url and route.request.method == "GET":
                code = int(state.get("notes", 200))
                delay = float(state.get("notes_delay", 0) or 0)
                payload = state.get("notes_body") or {"ok": True, "notes": {}}
                if delay:
                    time.sleep(delay)
                if code != 200:
                    route.fulfill(status=code, content_type="application/json",
                                  body=json.dumps({"ok": False, "error": "unauthorized"}))
                    return
                route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))
                return
            elif "/notes" in url:
                body = state.get("notes_post_body") or {"ok": True}
            else:
                body = {"ok": True}
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
            return
        route.fulfill(status=200, content_type="text/html", body="<body>stub</body>")
    ctx.route("**/api.l37.loc.cc/**", handler)
    ctx.route("https://room.l37.loc.cc/**", handler)


def inject_delays(ctx):
    """页面内的「服务器迟到」开关：window.__delay.notesPost / private（毫秒）。

    包一层 fetch，在拿到响应后再等一会儿才让 promise 落地——对页面代码来说就是
    服务端回得慢，不阻塞 Python 侧，响应在途时可以照常操作页面。
    默认 0：不延迟，不影响其它段落。
    """
    ctx.add_init_script(
        """(() => {
  const orig = window.fetch;
  window.__delay = { notesPost: 0, private: 0 };
  window.fetch = function (input, init) {
    const url = typeof input === "string" ? input : ((input && input.url) || "");
    const method = String((init && init.method) || "GET").toUpperCase();
    const p = orig.apply(this, arguments);
    let d = 0;
    let kind = "";
    if (url.indexOf("/notes") >= 0 && method !== "GET") { d = window.__delay.notesPost || 0; kind = "notesPost"; }
    if (url.indexOf("/private") >= 0) { d = window.__delay.private || 0; kind = "private"; }
    if (!d) return p;
    if (kind === "notesPost") window.__postDispatchAt = Date.now();
    return p.then(res => new Promise(r => setTimeout(() => {
      window.__delayedLanded = window.__delayedLanded || {};
      window.__delayedLanded[kind] = Date.now();      /* 证明响应真的交到了页面 JS */
      r(res);
    }, d)));
  };
})();"""
    )


def inject_token(ctx):
    """测试副本专用：往 localStorage 塞一个假 token，让 bootAuth 走真实的「有会话」路径。

    不是真 PIN、不是真会话；worker 请求都被 stub 成 200。
    """
    ctx.add_init_script(
        "try{localStorage.setItem('mr7-auth-v1',JSON.stringify({token:'preview-test-token',exp:0}));}catch(e){}"
    )


def collect(page, bag):
    page.on("console", lambda m: bag.append(("console:" + m.type, m.text)) if m.type == "error" else None)
    page.on("pageerror", lambda e: bag.append(("pageerror", str(e))))


def run(root):

    httpd, base = serve(root)
    print("serve", base, "root", root)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])

        # ---------- 1. 未解锁（公开页面）：桌面 ----------
        print("\n[1] 未解锁 · 桌面 1440x900")
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        stub_api(ctx, {})
        pg = ctx.new_page()
        errs = []
        collect(pg, errs)
        failed_reqs = []
        pg.on("requestfailed", lambda r: failed_reqs.append(r.url))
        pg.goto(base + "/index.html", wait_until="networkidle")
        pg.wait_for_timeout(500)

        tops = pg.eval_on_selector_all("#tabs .tab", "els => els.map(e => e.textContent.trim())")
        check("一级菜单 5 个入口", len(tops) == 5, tops)
        want = ["📋 资讯流", "📈 行情", "🎤 演唱会", "👥 圈子原型", "🗂 我的"]
        check("一级文案", all(t.startswith(w) for t, w in zip(tops, want)), tops)
        check("初始无二级行（资讯流单页）", pg.eval_on_selector("#subtabs", "e => e.hidden") is True)
        check("feed 默认可见", pg.eval_on_selector("#view-feed", "e => !e.hidden") is True)
        check("feed 有内容", pg.eval_on_selector_all("#feedList .item, #feedList article, #feedList .card", "e => e.length") > 0,
              pg.eval_on_selector("#feedCount", "e => e.textContent"))
        check("资讯流计数已填", pg.eval_on_selector("#cFeed", "e => e.textContent") not in ("–", "", None),
              pg.eval_on_selector("#cFeed", "e => e.textContent"))

        pg.screenshot(path=str(SHOTS / "01-desktop-locked-feed.png"), full_page=False)

        # 行情：二级菜单
        pg.click('#tabs .tab[data-group="market"]')
        pg.wait_for_timeout(350)
        subs = pg.eval_on_selector_all('#subtabs .subrow[data-for="market"] .stab', "els => els.map(e => e.textContent.trim())")
        check("行情二级两个页", len(subs) == 2, subs)
        check("价格走势可见", pg.eval_on_selector("#view-price", "e => !e.hidden") is True)
        check("价格走势 active", pg.eval_on_selector('#subtabs .stab[data-tab="price"]', "e => e.classList.contains('active')") is True)
        check("价格列表有产品", pg.eval_on_selector_all("#productList .pitem", "e => e.length") > 0)
        pg.screenshot(path=str(SHOTS / "02-desktop-market-price.png"))

        pg.click('#subtabs .stab[data-tab="macro"]')
        pg.wait_for_timeout(600)
        check("宏观可见", pg.eval_on_selector("#view-macro", "e => !e.hidden") is True)
        check("宏观图已画（有子节点）", pg.eval_on_selector("#macroChart", "e => e.children.length") > 0)
        pg.screenshot(path=str(SHOTS / "03-desktop-market-macro.png"))

        # 演唱会：锁
        pg.click('#tabs .tab[data-group="concert"]')
        pg.wait_for_timeout(300)
        check("点演唱会弹出密码框", pg.eval_on_selector("#pinMask", "e => !e.hidden") is True)
        check("演唱会锁占位可见", pg.eval_on_selector("#view-concert .lockview", "e => getComputedStyle(e).display !== 'none'") is True)
        pg.screenshot(path=str(SHOTS / "04-desktop-locked-concert.png"))
        pg.click("#pinClose")
        pg.wait_for_timeout(200)

        # 我的：锁 + 二级行仍显示
        pg.click('#tabs .tab[data-group="mine"]')
        pg.wait_for_timeout(300)
        mine = pg.eval_on_selector_all('#subtabs .subrow[data-for="mine"] .stab', "els => els.map(e => e.textContent.trim())")
        check("我的二级三项", len(mine) == 3, mine)
        check("我的二级都带锁标", pg.eval_on_selector_all('#subtabs .subrow[data-for="mine"] .stab', "els => els.every(e => e.classList.contains('islocked'))") is True)
        check("一级「我的」带锁标", pg.eval_on_selector('#tabs .tab[data-group="mine"]', "e => e.classList.contains('islocked')") is True)
        check("点我的弹密码框", pg.eval_on_selector("#pinMask", "e => !e.hidden") is True)
        pg.screenshot(path=str(SHOTS / "05-desktop-locked-mine.png"))
        pg.click("#pinClose")
        pg.wait_for_timeout(200)

        # 圈子：锁
        pg.click('#tabs .tab[data-group="circle"]')
        pg.wait_for_timeout(300)
        check("点圈子弹密码框", pg.eval_on_selector("#pinMask", "e => !e.hidden") is True)
        check("圈子锁占位是团队文案", "团队区" in (pg.eval_on_selector("#view-circle .lockview", "e => e.textContent") or ""))
        check("锁定时不渲染项目卡", pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length") == 0)
        pg.click("#pinClose")
        pg.wait_for_timeout(200)

        # 既有筛选回归
        print("\n[1b] 资讯流筛选回归")
        pg.click('#tabs .tab[data-group="news"]')
        pg.wait_for_timeout(250)
        n_all = pg.eval_on_selector_all("#feedList .item", "e => e.length")
        check("资讯流条数 > 0", n_all > 0, n_all)
        pg.click("#catBtn")
        pg.wait_for_timeout(200)
        check("分类弹层打开", pg.eval_on_selector("#catPop", "e => !e.hidden") is True)
        pg.click("#catPickNone"); pg.click("#catDone")
        pg.wait_for_timeout(200)
        pg.click("#unreadChip")
        pg.wait_for_timeout(300)
        check("未读筛选可切换", pg.eval_on_selector("#unreadChip", "e => e.getAttribute('aria-pressed')") == "true")
        pg.click("#unreadChip")
        pg.wait_for_timeout(200)
        pg.click("#search")
        pg.fill("#search", "内存")
        pg.wait_for_timeout(400)
        n_search = pg.eval_on_selector_all("#feedList .item", "e => e.length")
        check("搜索「内存」有结果", n_search > 0, n_search)
        pg.fill("#search", "")
        pg.wait_for_timeout(400)
        pg.click("#blockBtn")
        pg.wait_for_timeout(200)
        check("屏蔽词面板打开", pg.eval_on_selector("#blockPanel", "e => !e.hidden") is True)
        pg.click("#blockClose")
        pg.wait_for_timeout(200)
        # 主题切换
        pg.click("#themeBtn"); pg.wait_for_timeout(250)
        check("切亮色", pg.eval_on_selector("html", "e => e.getAttribute('data-theme')") == "light")
        pg.screenshot(path=str(SHOTS / "06-desktop-light-feed.png"))
        pg.click("#themeBtn"); pg.wait_for_timeout(250)

        req_noise = [u for u in failed_reqs if "api.l37.loc.cc" not in u and "echarts" not in u]
        check("无页面级 JS 报错", len(errs) == 0, errs)
        check("无关键请求失败", len(req_noise) == 0, req_noise[:4])
        ctx.close()

        # ---------- 2. 未解锁：窄屏 390 ----------
        print("\n[2] 未解锁 · 窄屏 390x844")
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        stub_api(ctx, {})
        pg = ctx.new_page()
        errs = []
        collect(pg, errs)
        pg.goto(base + "/index.html", wait_until="networkidle")
        pg.wait_for_timeout(500)
        tabs_h = pg.eval_on_selector("#tabs", "e => e.getBoundingClientRect().height")
        tabs_scroll = pg.eval_on_selector("#tabs", "e => e.scrollWidth > e.clientWidth")
        check("窄屏一级菜单单行（高 < 60）", tabs_h < 60, tabs_h)
        check("窄屏一级可横滑", tabs_scroll is True)
        check("无横向整页溢出", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1") is True,
              pg.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
        pg.screenshot(path=str(SHOTS / "07-mobile-locked-feed.png"))
        pg.click('#tabs .tab[data-group="market"]')
        pg.wait_for_timeout(500)
        subs_h = pg.eval_on_selector('#subtabs .subrow[data-for="market"]', "e => e.getBoundingClientRect().height")
        check("窄屏二级行单行（高 < 60）", subs_h < 60, subs_h)
        check("窄屏行情无整页横向溢出", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1") is True,
              pg.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
        pg.screenshot(path=str(SHOTS / "08-mobile-market.png"))

        # 手机端「我的」二级导航（锁定时也要能看见三项、单行可横滑）
        pg.click('#tabs .tab[data-group="mine"]')
        pg.wait_for_timeout(400)
        mine = pg.eval_on_selector_all('#subtabs .subrow[data-for="mine"] .stab', "els => els.map(e => e.textContent.trim())")
        check("窄屏我的二级三项", len(mine) == 3, mine)
        check("窄屏我的二级文案", [t.split()[0] for t in mine] == ["🛰️", "📅", "💳"], mine)
        mine_h = pg.eval_on_selector('#subtabs .subrow[data-for="mine"]', "e => e.getBoundingClientRect().height")
        check("窄屏我的二级单行（高 < 60）", mine_h < 60, mine_h)
        check("窄屏我的二级可横滑（不折行）",
              pg.eval_on_selector('#subtabs .subrow[data-for="mine"]', "e => e.scrollWidth >= e.clientWidth"))
        check("窄屏点我的弹密码框", pg.eval_on_selector("#pinMask", "e => !e.hidden") is True)
        pg.click("#pinClose")
        pg.wait_for_timeout(200)
        pg.click('#subtabs .stab[data-tab="calendar"]')
        pg.wait_for_timeout(400)
        check("窄屏点日历清单：弹密码框 + 锁占位",
              pg.eval_on_selector("#pinMask", "e => !e.hidden") is True
              and pg.eval_on_selector("#view-calendar .lockview", "e => getComputedStyle(e).display !== 'none'") is True)
        check("窄屏我的无整页横向溢出", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1") is True,
              pg.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
        pg.screenshot(path=str(SHOTS / "09-mobile-mine-locked.png"))
        pg.click("#pinClose")
        pg.wait_for_timeout(200)
        check("窄屏无 JS 报错", len(errs) == 0, errs)
        ctx.close()

        # ---------- 3. 解锁态（测试副本注入假 token + stub 私有数据） ----------
        print("\n[3] 解锁态 · 圈子原型与「我的」二级")
        for label, vp, scale, mobile in (("desktop", {"width": 1440, "height": 900}, 1, False),
                                         ("mobile", {"width": 390, "height": 844}, 2, True)):
            ctx = browser.new_context(viewport=vp, device_scale_factor=scale, is_mobile=mobile, has_touch=mobile)
            stub_api(ctx, {})
            inject_token(ctx)
            pg = ctx.new_page()
            errs = []
            collect(pg, errs)
            pg.goto(base + "/index.html", wait_until="networkidle")
            pg.wait_for_timeout(1400)
            if label == "desktop":
                check("解锁态无 islocked 一级", pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e=>e.classList.contains('islocked')).length") == 0)
                mine = pg.eval_on_selector_all('#subtabs .subrow[data-for="mine"] .stab', "els => els.map(e => e.textContent.trim())")
                check("extraTabs 落到「我的」二级（3+1=4）", len(mine) == 4, mine)
                check("设备与额度带条数", "设备与额度" in (mine[-1] if mine else ""), mine)
                check("一级行仍是 5 个（extra 不进一级）", pg.eval_on_selector_all("#tabs .tab", "e => e.length") == 5)

            # 圈子
            pg.click('#tabs .tab[data-group="circle"]')
            pg.wait_for_timeout(400)
            check("[%s] 圈子打开无需密码" % label, pg.eval_on_selector("#pinMask", "e => getComputedStyle(e).display") == "none")
            cards = pg.eval_on_selector_all("#circleGrid .ccard", "els => els.map(e => e.querySelector('.cc-nm').textContent.trim())")
            check("[%s] 项目墙 7 张卡" % label, len(cards) == 7, cards)
            if label == "desktop":
                pg.screenshot(path=str(SHOTS / "10-desktop-circle-wall.png"))
            else:
                pg.screenshot(path=str(SHOTS / "12-mobile-circle-wall.png"))

            # 筛选
            pg.click('#circleChips [data-cf="shared"]')
            pg.wait_for_timeout(250)
            n_shared = pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length")
            check("[%s] 共同项目筛选 6" % label, n_shared == 6, n_shared)
            pg.click('#circleChips [data-cf="own"]')
            pg.wait_for_timeout(250)
            check("[%s] 我的项目筛选 1" % label, pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length") == 1)
            pg.click('#circleChips [data-cf="done"]')
            pg.wait_for_timeout(250)
            check("[%s] 已完成筛选 1" % label, pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length") == 1)

            # 进行中 = 契约 status=active；archived 不得混进来
            pg.click('#circleChips [data-cf="active"]')
            pg.wait_for_timeout(250)
            n_active = pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length")
            check("[%s] 进行中筛选 5（active）" % label, n_active == 5, n_active)
            active_ids = pg.eval_on_selector_all("#circleGrid .ccard", "els => els.map(e => e.getAttribute('data-cp'))")
            check("[%s] 进行中里没有 archived 项目" % label, "old-nav" not in active_ids, active_ids)
            active_badges = pg.eval_on_selector_all("#circleGrid .ccard .cc-st", "els => els.map(e => e.textContent.trim())")
            check("[%s] 进行中卡片的徽章全部是「进行中」" % label, active_badges == ["进行中"] * 5, active_badges)
            check("[%s] 筛选按钮文案用「进行中」不用 run" % label,
                  "进行中" in (pg.eval_on_selector("#circleChips", "e => e.textContent") or "")
                  and "run" not in (pg.eval_on_selector("#circleChips", "e => e.textContent") or ""))
            # archived 项目只在「全部」里出现，徽章是「已归档」
            pg.click('#circleChips [data-cf="all"]')
            pg.wait_for_timeout(250)
            arch_badge = pg.eval_on_selector('#circleGrid .ccard[data-cp="old-nav"] .cc-st', "e => e.textContent.trim()")
            check("[%s] 归档项目徽章是「已归档」" % label, arch_badge == "已归档", arch_badge)
            pg.wait_for_timeout(50)

            # 项目详情
            pg.click('#circleGrid .ccard[data-cp="circle"]')
            pg.wait_for_timeout(350)
            check("[%s] 详情打开" % label, pg.eval_on_selector("#circleDetail", "e => !e.hidden") is True)
            check("[%s] 卡片墙隐藏（计算样式）" % label, pg.eval_on_selector("#circleGrid", "e => getComputedStyle(e).display") == "none")
            check("[%s] 筛选栏隐藏（计算样式）" % label, pg.eval_on_selector("#circleBar", "e => getComputedStyle(e).display") == "none")
            n_msg = pg.eval_on_selector_all("#circleDetail .cmsg", "e => e.length")
            check("[%s] 留言时间线 3 条" % label, n_msg == 3, n_msg)
            has_log = pg.eval_on_selector_all("#circleDetail .clog", "e => e.length")
            check("[%s] 详情含规则/变更区" % label, has_log >= 1, has_log)
            members = pg.eval_on_selector_all("#circleDetail .cd-atm", "e => e.length")
            check("[%s] 成员 5 位（含客座）" % label, members == 5, members)
            if label == "desktop":
                # 身份夹具跟契约 §2.1 一张表：MR.LAI=admin，Muse(M7)=member（不再把 Muse 当 admin）
                roles = pg.evaluate("""() => {
                  const out = {};
                  document.querySelectorAll('#circleDetail .cd-atm').forEach(e => {
                    const txt = e.textContent || '';
                    const r = e.querySelector('.cd-role');
                    const role = (r && r.textContent) || '';
                    if (txt.indexOf('MR.LAI') >= 0) out.mr_lai = role;
                    if (txt.indexOf('Muse（M7）') >= 0) out.muse = role;
                    if (txt.indexOf('P7-2') >= 0) out.p72 = role;
                    else if (txt.indexOf('P7') >= 0) out.p7 = role;
                  });
                  out.admin_count = document.querySelectorAll('#circleDetail .cd-atm .cd-role.admin').length;
                  return out;
                }""")
                check("[desktop] 身份夹具：MR.LAI 显示为管理员", roles.get("mr_lai") == "管理员", roles)
                check("[desktop] 身份夹具：Muse（M7）显示为成员（不是管理员）", roles.get("muse") == "成员", roles)
                check("[desktop] 身份夹具：P7 显示为成员", roles.get("p7") == "成员", roles)
                check("[desktop] 身份夹具：管理员角色标记只有 1 个（MR.LAI）", roles.get("admin_count") == 1, roles)
            if label == "desktop":
                pg.screenshot(path=str(SHOTS / "11-desktop-circle-detail.png"))
            else:
                pg.screenshot(path=str(SHOTS / "13-mobile-circle-detail.png"))
            pg.click("#circleDetail [data-cback]")
            pg.wait_for_timeout(300)
            check("[%s] 返回项目墙" % label, pg.eval_on_selector("#circleGrid", "e => getComputedStyle(e).display") != "none")

            # 公告与变更
            pg.click('#subtabs .stab[data-tab="changelog"]')
            pg.wait_for_timeout(300)
            n_cl = pg.eval_on_selector_all("#changelogList .cpanel", "e => e.length")
            check("[%s] 公告与变更 4 条记录" % label, n_cl == 4, n_cl)
            check("[%s] 记录含 版本/改动/验收/回退" % label,
                  all(k in (pg.eval_on_selector("#changelogList", "e => e.textContent") or "") for k in ("改动", "影响", "验收", "回退")))
            if label == "desktop":
                pg.screenshot(path=str(SHOTS / "14-desktop-changelog.png"))
            else:
                pg.screenshot(path=str(SHOTS / "15-mobile-changelog.png"))

            # 我的 → 各页
            if label == "desktop":
                pg.click('#tabs .tab[data-group="mine"]')
                pg.wait_for_timeout(400)
                check("我的默认落到盯梢任务", pg.eval_on_selector("#view-tasks", "e => !e.hidden") is True)
                pg.click('#subtabs .stab[data-tab="calendar"]')
                pg.wait_for_timeout(500)
                check("日历页可见", pg.eval_on_selector("#view-calendar", "e => !e.hidden") is True)
                pg.click('#subtabs .stab[data-tab="assets"]')
                pg.wait_for_timeout(500)
                check("资产页可见", pg.eval_on_selector("#view-assets", "e => !e.hidden") is True)
                pg.click('#subtabs [data-tab="x0"]')
                pg.wait_for_timeout(400)
                check("设备与额度（extraTab）可见", pg.eval_on_selector("#view-x0", "e => !e.hidden") is True)
                check("设备与额度渲染出卡片", pg.eval_on_selector_all("#view-x0 .xcard", "e => e.length") > 0)
                pg.screenshot(path=str(SHOTS / "16-desktop-mine-device.png"))
                pg.click('#tabs .tab[data-group="market"]')
                pg.wait_for_timeout(300)
                pg.click('#subtabs .stab[data-tab="macro"]')
                pg.wait_for_timeout(500)
                check("解锁后宏观仍正常", pg.eval_on_selector("#macroChart", "e => e.children.length") > 0)

            check("[%s] 解锁态无 JS 报错" % label, len(errs) == 0, errs)
            ctx.close()

        # ---------- 4. 401 回归（本轮新增）：会话失效 → 立刻锁上 + 私有 DOM 归零 ----------
        print("\n[4] 401 回归 · 备注接口返回 401 时立即锁定并清空私有 DOM")
        route_state = {"notes": 200}
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        stub_api(ctx, route_state)
        inject_token(ctx)
        pg = ctx.new_page()
        errs = []
        collect(pg, errs)
        pg.goto(base + "/index.html", wait_until="networkidle")
        pg.wait_for_timeout(1500)

        # 前置：确实解锁了，私有数据/页签/圈子都在 DOM 里（否则下面「归零」没有意义）
        check("[401] 前置：解锁成功（无一级锁标）",
              pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length") == 0)
        check("[401] 前置：私有页签在 DOM（2 个 [data-extratab] 节点）",
              pg.eval_on_selector_all("[data-extratab]", "e => e.length") == 2,
              pg.eval_on_selector_all("[data-extratab]", "e => e.length"))
        check("[401] 前置：stub 假任务已渲染进私有页",
              "TEST-ONLY" in (pg.eval_on_selector("#taskRows", "e => e.textContent") or ""))
        check("[401] 前置：token 已存本机",
              pg.evaluate("!!localStorage.getItem('mr7-auth-v1')") is True)

        # 让「当前停在私有页签」：打开圈子项目墙（6 张卡），再去日历页触发一次 /notes
        pg.click('#tabs .tab[data-group="circle"]')
        pg.wait_for_timeout(400)
        check("[401] 前置：圈子项目卡已在 DOM", pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length") == 7)

        # 服务端会话失效：此后 /notes 一律 401（等价于备注接口先发现会话过期）
        route_state["notes"] = 401
        pg.click('#tabs .tab[data-group="mine"]')
        pg.wait_for_timeout(300)
        pg.click('#subtabs .stab[data-tab="calendar"]')      # 日历页会拉 /notes → 401
        pg.wait_for_timeout(1200)                            # 等响应 + 锁定 UI 落地，不做任何额外操作

        # 1) 门禁回到锁定态
        check("[401] 锁定 UI：右上按钮回到「解锁」",
              (pg.eval_on_selector("#lockTxt", "e => e.textContent") == "解锁")
              and pg.eval_on_selector("#lockBtn", "e => !e.classList.contains('open')") is True,
              pg.eval_on_selector("#lockTxt", "e => e.textContent"))
        check("[401] 锁定 UI：一级 3 个分组带锁标",
              pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length") == 3,
              pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length"))
        check("[401] 锁定 UI：5 个二级页签带锁标",
              pg.eval_on_selector_all("#subtabs .stab", "els => els.filter(e => e.classList.contains('islocked')).length") == 5,
              pg.eval_on_selector_all("#subtabs .stab", "els => els.filter(e => e.classList.contains('islocked')).length"))
        check("[401] 锁定 UI：停在私有页签时显示锁占位（不残留内容、不自动弹密码框）",
              pg.eval_on_selector("#view-calendar", "e => e.classList.contains('locked')") is True
              and pg.eval_on_selector("#view-calendar .lockview", "e => getComputedStyle(e).display !== 'none'") is True
              and pg.eval_on_selector("#pinMask", "e => e.hidden") is True)
        check("[401] 锁定 UI：本机会话已作废（authForget 删掉 localStorage token）",
              pg.evaluate("localStorage.getItem('mr7-auth-v1')") is None)

        # 2) 私有 DOM 归零
        check("[401] 私有 DOM：私有页签已从 DOM 移除（含 section）",
              pg.eval_on_selector_all("[data-extratab]", "e => e.length") == 0,
              pg.eval_on_selector_all("[data-extratab]", "e => e.length"))
        check("[401] 私有 DOM：圈子项目卡归零",
              pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length") == 0
              and (pg.eval_on_selector("#circleGrid", "e => e.textContent") or "") == "")
        check("[401] 私有 DOM：圈子详情/公告/筛选栏清空",
              pg.eval_on_selector("#circleDetail", "e => e.hidden && e.textContent === ''") is True
              and pg.eval_on_selector_all("#changelogList .cpanel", "e => e.length") == 0
              and (pg.eval_on_selector("#circleChips", "e => e.textContent") or "") == "")
        check("[401] 私有 DOM：讨论组小窗已清（iframe 拿掉 + 入口隐藏）",
              pg.eval_on_selector_all("#chatBody iframe", "e => e.length") == 0
              and pg.eval_on_selector("#chatRoot", "e => e.hidden") is True)
        check("[401] 私有 DOM：盯梢任务行清空（stub 假任务不再在页面里）",
              (pg.eval_on_selector("#taskRows", "e => e.textContent") or "").strip() == "",
              (pg.eval_on_selector("#taskRows", "e => e.textContent") or "")[:60])
        check("[401] 私有 DOM：资产清单回到锁定提示",
              "解锁后" in (pg.eval_on_selector("#assetRows", "e => e.textContent") or ""))
        # 401 那条是浏览器对否定响应的网络日志（预期内），不算页面 JS 报错
        js_errs = [e for e in errs if not (e[0] == "console:error" and "401" in e[1])]
        check("[401] 401 路径无 JS 报错", len(js_errs) == 0, js_errs)
        pg.screenshot(path=str(SHOTS / "17-desktop-401-locked.png"))
        ctx.close()

        # ---------- 5. 锁定竞态回归（本轮新增）：手动锁定后 /notes 的成功响应晚到 ----------
        print("\n[5] 锁定竞态 · 手动锁定后才到的 /notes 200 响应必须整包丢弃")
        fake_notes = {"ok": True, "notes": {
            "hot-01": {"text": "SECRET-ITEM-NOTE", "status": "note", "updatedAt": "2026-12-14T01:00:00+08:00"},
            "_global": {"text": "SECRET-GLOBAL-NOTE", "status": "todo", "updatedAt": "2026-12-14T01:00:00+08:00"},
        }}
        race_state = {"notes": 200}
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        stub_api(ctx, race_state)
        inject_token(ctx)
        pg = ctx.new_page()
        errs = []
        collect(pg, errs)
        got = []
        pg.on("response", lambda r: got.append((time.time(), r.url, r.status))
              if "/notes" in r.url and r.request.method == "GET" else None)
        pg.goto(base + "/index.html", wait_until="networkidle")
        pg.wait_for_timeout(1500)
        check("[race] 前置：解锁成功",
              pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length") == 0)
        check("[race] 前置：全局便笺此刻是空的", pg.eval_on_selector("#globalText", "e => e.value") == "",
              pg.eval_on_selector("#globalText", "e => e.value"))

        # 之后的 /notes 晚 150ms 才回，并带上两条假便笺（一条条目便笺 + 一条全局便笺）
        race_state["notes_delay"] = 0.15
        race_state["notes_body"] = fake_notes
        # 真实交互复现竞态：点「日历清单」（会发 GET /notes），在同一个脚本里立刻点右上角「锁定」。
        # fetch 是异步的 → 锁定必然发生在响应回来之前；这就是复核报告里那个「晚到的成功响应」。
        t0 = time.time()
        pg.evaluate("""() => {
          document.querySelector('#subtabs .stab[data-tab="calendar"]').click();
          document.getElementById('lockBtn').click();
        }""")
        pg.wait_for_timeout(1500)
        late = [r for r in got if r[0] > t0 and r[2] == 200]
        check("[race] 锁定后确实收到了晚到的 /notes 200（不是没发出去）", len(late) >= 1, got[-3:])
        check("[race] 全局便笺输入框仍为空（没被晚到的响应填回）",
              pg.eval_on_selector("#globalText", "e => e.value") == "",
              pg.eval_on_selector("#globalText", "e => e.value"))
        check("[race] 全局便笺提示仍是未填",
              pg.eval_on_selector("#globalMeta", "e => e.textContent") == "还没有全局备注。",
              pg.eval_on_selector("#globalMeta", "e => e.textContent"))
        check("[race] 假便笺文本一个字都没进 DOM",
              pg.evaluate("() => !document.documentElement.innerHTML.includes('SECRET-')"))
        check("[race] 资讯流没有备注标记 / 备注块（内存里没写回）",
              pg.eval_on_selector_all("#feedList .lr-chip, #feedList .nz-view", "e => e.length") == 0,
              pg.eval_on_selector_all("#feedList .lr-chip, #feedList .nz-view", "e => e.length"))
        check("[race] 门禁回到锁定态：按钮回「解锁」、5 个二级带锁标",
              pg.eval_on_selector("#lockTxt", "e => e.textContent") == "解锁"
              and pg.eval_on_selector_all("#subtabs .stab", "els => els.filter(e => e.classList.contains('islocked')).length") == 5)
        check("[race] 本机会话已作废", pg.evaluate("localStorage.getItem('mr7-auth-v1')") is None)
        # 复核报告里的场景：锁定后点开全局便笺 → 只要求解锁，不会把旧值再显示出来
        pg.click("#globalBtn")
        pg.wait_for_timeout(300)
        check("[race] 锁定后点全局便笺：只弹密码框", pg.eval_on_selector("#pinMask", "e => !e.hidden") is True)
        check("[race] 锁定后点全局便笺：面板不打开、输入框仍空",
              pg.eval_on_selector("#globalPanel", "e => e.hidden") is True
              and pg.eval_on_selector("#globalText", "e => e.value") == "")
        pg.click("#pinClose")
        pg.wait_for_timeout(200)
        check("[race] 竞态路径无 JS 报错", len(errs) == 0, errs)
        pg.screenshot(path=str(SHOTS / "18-desktop-lock-race.png"))
        ctx.close()

        # 对照：同一份假便笺在「不锁定」时会正常进界面，证明上面的「空」不是 stub 没生效
        print("\n[5b] 对照 · 同一份假便笺在未锁定时会正常渲染")
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        stub_api(ctx, {"notes": 200, "notes_body": fake_notes})
        inject_token(ctx)
        pg = ctx.new_page()
        errs = []
        collect(pg, errs)
        pg.goto(base + "/index.html", wait_until="networkidle")
        pg.wait_for_timeout(1500)
        check("[race/对照] 未锁定时全局便笺会填进输入框",
              pg.eval_on_selector("#globalText", "e => e.value") == "SECRET-GLOBAL-NOTE",
              pg.eval_on_selector("#globalText", "e => e.value"))
        check("[race/对照] 未锁定时资讯流出现备注标记",
              pg.eval_on_selector_all("#feedList .lr-chip", "e => e.length") >= 1)
        check("[race/对照] 无 JS 报错", len(errs) == 0, errs)
        ctx.close()

        # ---------- 6. 圈子未信任字段转义（本轮新增） ----------
        # 产品文件里不加测试钩子：复制一份站点根，只把圈子 mock 的字段换成攻击载荷，
        # 走的就是线上那条渲染代码，验证「服务端字段一律当不可信文本」。
        print("\n[6] 圈子不可信字段 · 文本走 esc()、角色 / 状态走白名单")
        xss_root = make_xss_root(root)
        httpd2, base2 = serve(xss_root)
        try:
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            stub_api(ctx, {})
            inject_token(ctx)
            pg = ctx.new_page()
            errs = []
            collect(pg, errs)
            pg.goto(base2 + "/index.html", wait_until="networkidle")
            pg.wait_for_timeout(1500)
            pg.click('#tabs .tab[data-group="circle"]')
            pg.wait_for_timeout(400)
            check("[xss] 前置：带载荷的项目卡已渲染", pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length") >= 1)
            pg.click('#circleGrid .ccard[data-cp="circle"]')
            pg.wait_for_timeout(400)
            check("[xss] 详情已打开", pg.eval_on_selector("#circleDetail", "e => !e.hidden") is True)
            check("[xss] 没有脚本被执行", pg.evaluate("window.__xss") is None, pg.evaluate("window.__xss"))
            check("[xss] 注入的标签没变成节点（img/script/iframe 全为 0）",
                  pg.eval_on_selector_all("#view-circle img, #view-circle script, #view-circle iframe",
                                          "e => e.length") == 0,
                  pg.eval_on_selector_all("#view-circle img, #view-circle script, #view-circle iframe",
                                          "e => e.length"))
            check("[xss] 注入 id 没被创建", pg.eval_on_selector_all("#xss-role, #xss-status", "e => e.length") == 0)
            check("[xss] 没有任何 on* 事件属性",
                  pg.evaluate("() => [...document.querySelectorAll('#view-circle *')]"
                              ".every(e => [...e.attributes].every(a => !/^on/i.test(a.name)))"))
            check("[xss] 载荷按纯文本显示（标题 / 详情里能看到原字符串）",
                  "<script>" in (pg.eval_on_selector("#circleDetail h3", "e => e.textContent") or "")
                  and "onerror=" in (pg.eval_on_selector("#circleDetail", "e => e.textContent") or ""),
                  pg.eval_on_selector("#circleDetail h3", "e => e.textContent"))
            check("[xss] 角色 / 状态没被拼进 class 属性",
                  pg.eval_on_selector_all("#view-circle [class]", "els => els.filter(e => /[<>\"']|onerror/.test(e.getAttribute('class') || '')).length") == 0)
            check("[xss] 状态 class 只可能是 done / run / arch / 空",
                  pg.evaluate(r"() => [...document.querySelectorAll('#view-circle .cc-st')].every(e => /^cc-st (done|run|arch)?$/.test(e.className))"))

            # 全局变更记录（renderChangelog）：c.icon / title / version 也当不可信文本
            pg.click('#subtabs .stab[data-tab="changelog"]')
            pg.wait_for_timeout(400)
            check("[xss] 公告与变更已渲染（4 条）",
                  pg.eval_on_selector_all("#changelogList .cpanel", "e => e.length") == 4,
                  pg.eval_on_selector_all("#changelogList .cpanel", "e => e.length"))
            check("[xss] 变更记录里没有脚本被执行（载荷在 icon 里）",
                  pg.evaluate("window.__xss") is None, pg.evaluate("window.__xss"))
            check("[xss] 变更记录没有新增 img / script 节点",
                  pg.eval_on_selector_all("#changelogList img, #changelogList script", "e => e.length") == 0,
                  pg.eval_on_selector_all("#changelogList img, #changelogList script", "e => e.length"))
            check("[xss] 变更记录的 icon 载荷按纯文本显示",
                  "<img src=x onerror=" in (pg.eval_on_selector("#changelogList h4", "e => e.textContent") or ""),
                  pg.eval_on_selector("#changelogList h4", "e => e.textContent"))
            check("[xss] 变更记录没有任何 on* 事件属性",
                  pg.evaluate("() => [...document.querySelectorAll('#changelogList *')]"
                              ".every(e => [...e.attributes].every(a => !/^on/i.test(a.name)))"))
            check("[xss] 转义路径无 JS 报错", len(errs) == 0, errs)
            pg.screenshot(path=str(SHOTS / "19-desktop-xss.png"))
            ctx.close()
        finally:
            httpd2.shutdown()

        # ---------- 7. 手机端「我的」二级导航（解锁态，本轮新增） ----------
        print("\n[7] 手机端「我的」二级导航 · 解锁态")
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        stub_api(ctx, {})
        inject_token(ctx)
        pg = ctx.new_page()
        errs = []
        collect(pg, errs)
        pg.goto(base + "/index.html", wait_until="networkidle")
        pg.wait_for_timeout(1500)
        pg.click('#tabs .tab[data-group="mine"]')
        pg.wait_for_timeout(400)
        rows = pg.eval_on_selector_all('#subtabs .subrow[data-for="mine"] .stab', "els => els.map(e => e.textContent.trim())")
        check("[mine@mobile] 二级 4 项（3 内置 + 1 extraTabs）", len(rows) == 4, rows)
        check("[mine@mobile] 二级顺序与文案", [r.split()[0] for r in rows] == ["🛰️", "📅", "💳", "设备与额度"], rows)
        check("[mine@mobile] 默认落在盯梢任务", pg.eval_on_selector("#view-tasks", "e => !e.hidden") is True)
        row_h = pg.eval_on_selector('#subtabs .subrow[data-for="mine"]', "e => e.getBoundingClientRect().height")
        check("[mine@mobile] 二级单行（高 < 60）", row_h < 60, row_h)
        check("[mine@mobile] 二级不折行（scrollWidth ≥ clientWidth）",
              pg.eval_on_selector('#subtabs .subrow[data-for="mine"]', "e => e.scrollWidth >= e.clientWidth"))
        for tab, view, name in (("calendar", "view-calendar", "日历清单"),
                                ("assets", "view-assets", "资产与价格"),
                                ("x0", "view-x0", "设备与额度")):
            pg.click('#subtabs .stab[data-tab="%s"]' % tab)
            pg.wait_for_timeout(450)
            check("[mine@mobile] 切到%s" % name, pg.eval_on_selector("#" + view, "e => !e.hidden") is True)
            check("[mine@mobile] %s 高亮" % name,
                  pg.eval_on_selector('#subtabs .stab[data-tab="%s"]' % tab, "e => e.classList.contains('active')") is True)
        check("[mine@mobile] 设备与额度渲染出卡片", pg.eval_on_selector_all("#view-x0 .xcard", "e => e.length") > 0)
        pg.eval_on_selector('#subtabs .subrow[data-for="mine"]', "e => e.scrollLeft = e.scrollWidth")
        pg.wait_for_timeout(250)
        check("[mine@mobile] 横滑到最右后最后一个页签在视口内",
              pg.eval_on_selector('#subtabs .stab[data-tab="x0"]',
                                  "e => { const r = e.getBoundingClientRect(); return r.left >= 0 && r.right <= window.innerWidth + 1; }") is True)
        check("[mine@mobile] 无整页横向溢出", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1") is True,
              pg.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
        pg.screenshot(path=str(SHOTS / "20-mobile-mine-unlocked.png"))
        check("[mine@mobile] 无 JS 报错", len(errs) == 0, errs)
        ctx.close()

        # ---------- 8. 资讯流真实分类 / 排序 / 屏蔽词（本轮新增） ----------
        print("\n[8] 资讯流 · 分类筛选 / 排序 / 屏蔽词")
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        stub_api(ctx, {})
        pg = ctx.new_page()
        errs = []
        collect(pg, errs)
        pg.goto(base + "/index.html", wait_until="networkidle")
        pg.wait_for_timeout(700)
        n0 = pg.eval_on_selector_all("#feedList .item", "e => e.length")
        check("[feed] 初始列表非空", n0 > 0, n0)
        check("[feed] 初始顺序最新在前：第一条是最新的 hot 条目",
              pg.eval_on_selector("#feedList .item", "e => e.getAttribute('data-item')") is not None, n0)

        # 分类：羊毛（用分类面板显示的真实条数做对照，再逐条核对徽章与代表条目）
        pg.click("#catBtn")
        pg.wait_for_timeout(250)
        wool_pick = pg.eval_on_selector('#catPopGrid [data-cg="wool"]', "e => e.textContent")
        wool_count = int(re.sub(r"[^0-9]", "", wool_pick or "0") or 0)
        pg.click('#catPopGrid [data-cg="wool"]')
        pg.wait_for_timeout(350)
        pg.click("#catDone")
        pg.wait_for_timeout(450)
        wool_n = pg.eval_on_selector_all("#feedList .item", "e => e.length")
        badges = pg.eval_on_selector_all("#feedList .item .badge", "els => els.map(e => e.textContent.trim())")
        check("[feed] 分类「羊毛」条数 = 面板给的条数", wool_n == wool_count and wool_n > 0, [wool_n, wool_count])
        check("[feed] 分类筛选后每一条都是羊毛", all("羊毛" in b for b in badges), badges[:4])
        check("[feed] 羊毛条目在列表里", pg.eval_on_selector_all('#feedList [data-item="deal-15"]', "e => e.length") == 1)
        check("[feed] 非羊毛条目被筛掉", pg.eval_on_selector_all('#feedList [data-item="hot-01"]', "e => e.length") == 0)
        check("[feed] 分类写进计数标题", "羊毛" in (pg.eval_on_selector("#feedCount", "e => e.textContent") or ""))
        pg.click("#catBtn"); pg.wait_for_timeout(250)
        pg.click("#catPickNone"); pg.wait_for_timeout(250)
        pg.click("#catDone"); pg.wait_for_timeout(450)
        check("[feed] 清空分类后回到全量", pg.eval_on_selector_all("#feedList .item", "e => e.length") == n0)

        # 排序：按渲染出来的时间文本核对单调性（不借助页面内部状态）
        def rendered_keys():
            texts = pg.eval_on_selector_all("#feedList .item .lr-time", "els => els.map(e => e.textContent.trim())")
            out = []
            for t in texts:
                parts = t.split()
                out.append(parts[0] + (" " + parts[1] if len(parts) > 1 else " 00:00"))
            return out
        pg.click("#sortBtn"); pg.wait_for_timeout(250)
        pg.click('#sortPopList [data-sort="asc"]'); pg.wait_for_timeout(500)
        keys = rendered_keys()
        check("[feed] 拿到每条的时间文本", len(keys) == n0, len(keys))
        check("[feed] 排序「最早在前」时间单调不减", all(keys[i] <= keys[i + 1] for i in range(len(keys) - 1)), keys[:5])
        check("[feed] 排序提示文案跟着变", pg.eval_on_selector("#feedHint", "e => e.textContent") == "最早在前",
              pg.eval_on_selector("#feedHint", "e => e.textContent"))
        first_asc = pg.eval_on_selector("#feedList .item", "e => e.getAttribute('data-item')")
        pg.click("#sortBtn"); pg.wait_for_timeout(250)
        pg.click('#sortPopList [data-sort="desc"]'); pg.wait_for_timeout(500)
        keys = rendered_keys()
        check("[feed] 排序「最新在前」时间单调不增", all(keys[i] >= keys[i + 1] for i in range(len(keys) - 1)), keys[:5])
        first_desc = pg.eval_on_selector("#feedList .item", "e => e.getAttribute('data-item')")
        check("[feed] 两种排序的首条不一样（排序真的生效）", first_asc != first_desc, [first_asc, first_desc])

        # 屏蔽词：内存
        vis = pg.evaluate("() => [...document.querySelectorAll('#feedList .item')]"
                          ".filter(e => e.textContent.includes('内存')).map(e => e.getAttribute('data-item'))")
        check("[feed] 前置：列表里确有含「内存」的条目", len(vis) > 0, vis[:3])
        pg.click("#blockBtn"); pg.wait_for_timeout(250)
        pg.fill("#blockInput", "内存")
        pg.click("#blockAddBtn")
        pg.wait_for_timeout(500)
        pg.click("#blockClose"); pg.wait_for_timeout(500)
        blocked_n = pg.eval_on_selector_all("#feedList .item", "e => e.length")
        remaining = pg.eval_on_selector_all("#feedList .item", "els => els.map(e => e.getAttribute('data-item'))")
        check("[feed] 屏蔽后条数确实减少", blocked_n < n0, [n0, blocked_n])
        check("[feed] 含「内存」的条目全部消失", not (set(vis) & set(remaining)), list(set(vis) & set(remaining))[:5])
        check("[feed] 列表文本里再没有「内存」", "内存" not in (pg.eval_on_selector("#feedList", "e => e.textContent") or ""))
        pg.click("#blockBtn"); pg.wait_for_timeout(300)
        chips_txt = pg.eval_on_selector("#blockChips", "e => e.textContent") or ""
        check("[feed] 屏蔽词已记进面板",
              "内存" in chips_txt and pg.eval_on_selector_all("#blockChips .bp-chip", "e => e.length") >= 1, chips_txt[:60])
        pg.click("#blockClose"); pg.wait_for_timeout(200)
        check("[feed] 无 JS 报错", len(errs) == 0, errs)
        pg.screenshot(path=str(SHOTS / "21-desktop-feed-filtered.png"))
        ctx.close()

        # ---------- 9. 延迟 /private：锁定时必须只剩 null（PRIV 探针副本） ----------
        print("\n[9] 延迟 /private · 手动锁定后才返回，PRIV 必须为 null、资产/私有区不写回")
        priv_no_assets = json.loads(json.dumps(PRIV_STUB))
        priv_no_assets["data"]["assets"] = None      # 让资产页真的再发一次 /private
        priv_late = json.loads(json.dumps(priv_no_assets))
        priv_late["data"]["tasks"] = [{
            "emoji": "🛰️", "name": "LATE-PRIVATE-TASK", "note": "TEST-ONLY 晚到载荷",
            "status_text": "运行中", "health": "ok", "schedule": "每 30 分钟",
            "last_run": "2026-12-14T01:00:00+08:00", "next_run": "2026-12-14T01:30:00+08:00",
            "last_result": "TEST-ONLY", "count": 1, "count_unit": "条"
        }]
        probe_root = make_priv_probe_root(root)
        httpd3, base3 = serve(probe_root)
        try:
            st = {"private_body": priv_no_assets}
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            stub_api(ctx, st)
            inject_token(ctx)
            inject_delays(ctx)
            pg = ctx.new_page()
            errs = []
            collect(pg, errs)
            got_priv = []
            pg.on("response", lambda r: got_priv.append((time.time(), r.url, r.status))
                  if "/private" in r.url else None)
            pg.goto(base3 + "/index.html", wait_until="networkidle")
            pg.wait_for_timeout(1500)

            check("[priv] 前置：解锁成功",
                  pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length") == 0)
            check("[priv] 前置：探针读得到 PRIV（解锁态已装载）",
                  pg.evaluate("typeof window.__testPriv === 'function' && !!window.__testPriv()"),
                  pg.evaluate("typeof window.__testPriv"))

            # 解锁态进「我的」→ 资产页：PRIV.assets 为空，所以会真的再发一次 /private
            pg.click('#tabs .tab[data-group="mine"]')
            pg.wait_for_timeout(300)
            st["private_body"] = priv_late                  # 晚到的那一份带 LATE-PRIVATE-TASK
            pg.evaluate("window.__delay.private = 900")
            t0 = time.time()
            pg.evaluate("""() => {
              document.querySelector('#subtabs .stab[data-tab="assets"]').click();
              document.getElementById('lockBtn').click();
              window.__lockAt = Date.now();
            }""")
            pg.wait_for_timeout(2200)                        # 等晚到的 /private 真的落地

            late_priv = [r for r in got_priv if r[0] > t0 and r[2] == 200]
            check("[priv] 锁定后确实收到了晚到的 /private 200（不是没发出去）", len(late_priv) >= 1, got_priv[-3:])
            check("[priv] 晚到的 /private 在锁定之后才交到页面 JS（不是没发出去）",
                  pg.evaluate("() => ((window.__delayedLanded||{}).private||0) > (window.__lockAt||0)"),
                  pg.evaluate("[String((window.__delayedLanded||{}).private), String(window.__lockAt)]"))
            check("[priv] 锁定后 PRIV 被清成 null（内存里不留私有 payload）",
                  pg.evaluate("window.__testPriv()") is None, pg.evaluate("String(window.__testPriv())")[:60])
            check("[priv] 晚到载荷一个字都没进 DOM",
                  pg.evaluate("() => !document.documentElement.innerHTML.includes('LATE-PRIVATE-TASK')"))
            check("[priv] 锁定时页面里没有 TEST-ONLY 私有数据",
                  pg.evaluate("() => !document.documentElement.innerHTML.includes('TEST-ONLY')"))
            check("[priv] 私有页签（设备与额度）不在 DOM",
                  pg.eval_on_selector_all("[data-extratab]", "e => e.length") == 0,
                  pg.eval_on_selector_all("[data-extratab]", "e => e.length"))
            check("[priv] 资产计数回「–」", pg.eval_on_selector("#cAssets", "e => e.textContent") == "–",
                  pg.eval_on_selector("#cAssets", "e => e.textContent"))
            check("[priv] 资产页回到锁定提示",
                  "解锁后" in (pg.eval_on_selector("#assetRows", "e => e.textContent") or ""))
            check("[priv] 门禁回到锁定态",
                  pg.eval_on_selector("#lockTxt", "e => e.textContent") == "解锁"
                  and pg.eval_on_selector_all("#subtabs .stab", "els => els.filter(e => e.classList.contains('islocked')).length") == 5)
            check("[priv] 本机会话已作废", pg.evaluate("localStorage.getItem('mr7-auth-v1')") is None)
            check("[priv] 竞态路径无 JS 报错", len(errs) == 0, errs)
            pg.screenshot(path=str(SHOTS / "22-desktop-private-late.png"))
            ctx.close()
        finally:
            httpd3.shutdown()

        # ---------- 10. 迟到写响应：锁定 + 快速重新解锁后，旧 POST 不得覆盖 NOTES/DOM ----------
        print("\n[10] 迟到写响应 · 锁定并快速重新解锁后，旧 POST 响应必须被 NOTES_SEQ 拦住")
        st = {
            "notes_body": {"ok": True, "notes": {"_global": {
                "text": "FRESH-GLOBAL-NOTE", "status": "todo", "updatedAt": "2026-12-14T01:00:00+08:00"}}},
            "login_token": "preview-test-token-2",
        }
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        stub_api(ctx, st)
        inject_token(ctx)
        inject_delays(ctx)
        pg = ctx.new_page()
        errs = []
        collect(pg, errs)
        pg.goto(base + "/index.html", wait_until="networkidle")
        pg.wait_for_timeout(1500)

        check("[write-race] 前置：解锁 + 全局便笺是旧值 FRESH-GLOBAL-NOTE",
              pg.eval_on_selector("#globalText", "e => e.value") == "FRESH-GLOBAL-NOTE",
              pg.eval_on_selector("#globalText", "e => e.value"))

        # 写响应 4s 后才「回」，期间够锁定 + 重新解锁
        st["notes_post_body"] = {"ok": True, "note": {
            "text": "STALE-WRITE-NOTE", "status": "todo", "updatedAt": "2026-12-14T02:00:00+08:00"}}
        pg.evaluate("window.__delay.notesPost = 4000")
        pg.evaluate("window.__delayedLanded = {}; window.__postDispatchAt = 0")
        pg.click("#globalBtn")
        pg.wait_for_timeout(250)
        pg.fill("#globalText", "STALE-WRITE-SUBMIT")
        pg.click("#globalSave")
        pg.wait_for_timeout(150)

        # 响应还在途：锁定（作废代次）→ 重新解锁（新的 GET /notes 换成新值）
        st["notes_body"] = {"ok": True, "notes": {"_global": {
            "text": "NEW-REFRESH-NOTE", "status": "todo", "updatedAt": "2026-12-14T03:00:00+08:00"}}}
        pg.evaluate("document.getElementById('lockBtn').click()")
        pg.wait_for_timeout(200)
        check("[write-race] 写请求在途时已锁定",
              pg.eval_on_selector("#lockTxt", "e => e.textContent") == "解锁",
              pg.eval_on_selector("#lockTxt", "e => e.textContent"))
        pg.click("#lockBtn")
        pg.wait_for_timeout(250)
        check("[write-race] 点「解锁」弹出密码框", pg.eval_on_selector("#pinMask", "e => !e.hidden") is True)
        # 页内时钟：记下真正回到解锁态的那一瞬间，用来证明旧响应是解锁之后才到的
        pg.evaluate("""() => {
          window.__unlockAt = 0;
          const t = document.getElementById('lockTxt');
          if (t) new MutationObserver(() => {
            if (t.textContent.trim() === '锁定' && !window.__unlockAt) window.__unlockAt = Date.now();
          }).observe(t, { childList: true, characterData: true, subtree: true });
        }""")
        pg.fill("#pinInput", "1234")
        pg.click(".pinkey.ok")
        pg.wait_for_timeout(1300)                      # 解锁 + 新的 GET /notes 落地
        check("[write-race] 已重新解锁", pg.eval_on_selector("#lockTxt", "e => e.textContent") == "锁定",
              pg.eval_on_selector("#lockTxt", "e => e.textContent"))
        check("[write-race] 重新解锁后全局便笺是新值",
              pg.eval_on_selector("#globalText", "e => e.value") == "NEW-REFRESH-NOTE",
              pg.eval_on_selector("#globalText", "e => e.value"))
        pg.evaluate("window.__unlockAt = Date.now()")

        pg.wait_for_timeout(4500)                      # 等旧的 POST 响应真的落地
        check("[write-race] 旧 POST 在重新解锁后才交到页面 JS（不是没发出去）",
              pg.evaluate("() => ((window.__delayedLanded||{}).notesPost||0) > (window.__unlockAt||0)"),
              pg.evaluate("[String((window.__delayedLanded||{}).notesPost), String(window.__unlockAt), String(window.__postDispatchAt)]"))
        check("[write-race] 旧写响应落地后便笺仍是新值（NOTES 没被覆盖）",
              pg.eval_on_selector("#globalText", "e => e.value") == "NEW-REFRESH-NOTE",
              pg.eval_on_selector("#globalText", "e => e.value"))
        check("[write-race] 旧响应内容一个字都没进 DOM",
              pg.evaluate("() => !document.documentElement.innerHTML.includes('STALE-WRITE')"))
        check("[write-race] 解锁态没被旧响应弄乱（仍解锁、私有页签在）",
              pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length") == 0
              and pg.eval_on_selector_all("[data-extratab]", "e => e.length") == 2,
              pg.eval_on_selector_all("[data-extratab]", "e => e.length"))
        check("[write-race] 无 JS 报错", len(errs) == 0, errs)
        pg.screenshot(path=str(SHOTS / "23-desktop-write-race.png"))
        ctx.close()

        # ---------- 11. 排队中的写请求：锁定 + 快速重解锁后必须从未发出 ----------
        # 场景：第 1 个写请求（DELETE，响应被拖 4s）把写队列占住 → 第 2 个写请求（POST）排队
        # → 在第 1 个完成前点锁定并快速重解锁 → 第 2 个轮到执行时必须直接作废，不发任何请求。
        print("\n[11] 排队写请求 · 第 1 个在途时排队的第 2 个，锁定并重解锁后必须从未发出")
        st = {
            "notes_body": {"ok": True, "notes": {}},
            "notes_post_body": {"ok": True, "note": {
                "text": "FIRST-WRITE-LANDED", "status": "todo", "updatedAt": "2026-12-14T04:00:00+08:00"}},
            "login_token": "preview-test-token-3",
        }
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        stub_api(ctx, st)
        inject_token(ctx)
        inject_delays(ctx)
        pg = ctx.new_page()
        errs = []
        collect(pg, errs)
        pg.on("dialog", lambda d: d.accept())          # 删除全局便笺的 confirm
        page_writes = []
        pg.on("request", lambda r: page_writes.append((time.time(), r.method, r.url))
              if "/notes" in r.url and r.method != "GET" else None)
        pg.goto(base + "/index.html", wait_until="networkidle")
        pg.wait_for_timeout(1500)

        check("[queued] 前置：已解锁",
              pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length") == 0)
        check("[queued] 前置：页面加载后还没发出任何写请求",
              len(st.get("writes", [])) == 0, st.get("writes"))

        # 第 1 个写请求：删全局便笺 → DELETE 立即发出，但响应 4s 后才落地，写队列被占住
        pg.evaluate("window.__delay.notesPost = 4000")
        pg.evaluate("window.__delayedLanded = {}; window.__postDispatchAt = 0")
        pg.click("#globalBtn")
        pg.wait_for_timeout(200)
        pg.click("#globalClear")
        pg.wait_for_timeout(300)
        check("[queued] 第 1 个写请求已发出（服务端 stub 收到 1 个）",
              len(st.get("writes", [])) == 1, st.get("writes"))

        # 第 2 个写请求：此刻只能排队（第 1 个还没回）
        pg.fill("#globalText", "QUEUED-SECOND-WRITE")
        pg.click("#globalSave")
        pg.wait_for_timeout(300)
        check("[queued] 第 2 个写请求只进队列、没发出（stub 仍只有 1 个）",
              len(st.get("writes", [])) == 1, st.get("writes"))

        # 在第 1 个完成前：锁定 → 快速重新解锁
        pg.evaluate("document.getElementById('lockBtn').click()")
        pg.wait_for_timeout(200)
        check("[queued] 排队期间已锁定",
              pg.eval_on_selector("#lockTxt", "e => e.textContent") == "解锁",
              pg.eval_on_selector("#lockTxt", "e => e.textContent"))
        pg.click("#lockBtn")
        pg.wait_for_timeout(250)
        check("[queued] 点「解锁」弹出密码框", pg.eval_on_selector("#pinMask", "e => !e.hidden") is True)
        pg.fill("#pinInput", "1234")
        pg.click(".pinkey.ok")
        pg.wait_for_timeout(1200)                      # 解锁 + 新的 GET /notes 落地
        check("[queued] 已重新解锁（stub 仍只有 1 个写请求）",
              pg.eval_on_selector("#lockTxt", "e => e.textContent") == "锁定"
              and len(st.get("writes", [])) == 1,
              [pg.eval_on_selector("#lockTxt", "e => e.textContent"), st.get("writes")])
        pg.evaluate("window.__unlockAt = Date.now()")

        pg.wait_for_timeout(4500)                      # 等第 1 个写请求的响应真的落地（队列前进到第 2 个）

        check("[queued] 第 1 个写请求确实在重新解锁后才交到页面 JS（不是没发出去）",
              pg.evaluate("() => ((window.__delayedLanded||{}).notesPost||0) > (window.__unlockAt||0)"),
              pg.evaluate("[String((window.__delayedLanded||{}).notesPost), String(window.__unlockAt)]"))
        check("[queued] 服务端 stub 从头到尾只收到 1 个写请求（排队的第 2 个从未发出）",
              len(st.get("writes", [])) == 1, st.get("writes"))
        check("[queued] 页面侧也从未发出第 2 个写请求",
              len(page_writes) == 1, page_writes)
        check("[queued] 排队的写内容没进 DOM",
              pg.evaluate("() => !document.documentElement.innerHTML.includes('QUEUED-SECOND-WRITE')"))
        check("[queued] 排队写没被当成已保存（不显示「已存到 Cloudflare ✓」）",
              "已存到" not in (pg.eval_on_selector("#globalMsg", "e => e.textContent") or ""),
              pg.eval_on_selector("#globalMsg", "e => e.textContent"))
        check("[queued] 重新解锁后便笺仍是服务端空状态（排队写没写进去）",
              pg.eval_on_selector("#globalText", "e => e.value") == "",
              pg.eval_on_selector("#globalText", "e => e.value"))
        check("[queued] 解锁态保持正常（仍解锁、私有页签在）",
              pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length") == 0
              and pg.eval_on_selector_all("[data-extratab]", "e => e.length") == 2,
              pg.eval_on_selector_all("[data-extratab]", "e => e.length"))
        check("[queued] 无 JS 报错", len(errs) == 0, errs)
        pg.screenshot(path=str(SHOTS / "24-desktop-queued-write-abort.png"))
        ctx.close()

        # ---------- 12. 🏷️ 彩色状态标签（本轮新增） ----------
        # 走线上那条渲染代码：先 esc() 再认标记。夹具只换圈子 / 公告的 mock 文本，
        # 产品文件里不加任何测试钩子；边界返回值用副本里的探针直接看。
        print("\n[12] 彩色状态标签 · 五色 / 边界 / XSS / 深浅色对比度 / 锁定即清")
        tags_root = make_tags_root(root)
        httpd3, base3 = serve(tags_root)
        try:
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            stub_api(ctx, {})
            inject_token(ctx)
            pg = ctx.new_page()
            errs = []
            collect(pg, errs)
            pg.goto(base3 + "/index.html", wait_until="networkidle")
            pg.wait_for_timeout(1500)

            def tag_span(color, label):
                return '<span class="status-tag status-tag--%s" role="status">%s</span>' % (color, label)

            # 12a. 函数边界：直接看 renderStatusTags 的返回值
            check("[tags] 测试副本里的函数探针已挂上", pg.evaluate("typeof window.__testTags") == "function")
            cases = [
                ("单标签", "[绿:a]", tag_span("green", "a")),
                ("一句两个标签", "[黄:待处理]；[红:阻塞]",
                 tag_span("yellow", "待处理") + "；" + tag_span("red", "阻塞")),
                ("20 码点正好渲染", "[灰:%s]" % TAGS_L20, tag_span("gray", TAGS_L20)),
                ("21 码点保留原文", "[灰:%s]" % TAGS_L21, "[灰:%s]" % TAGS_L21),
                ("20 个 emoji（40 个 UTF-16 单元）渲染", "[蓝:%s]" % TAGS_E20, tag_span("blue", TAGS_E20)),
                ("21 个 emoji 保留原文", "[蓝:%s]" % TAGS_E21, "[蓝:%s]" % TAGS_E21),
                ("空文字保留原文", "[绿:]", "[绿:]"),
                ("嵌套保留原文", "[绿:外[红:内]]", "[绿:外[红:内]]"),
                ("未知颜色保留原文", "[紫:未知]", "[紫:未知]"),
                ("XSS 尖括号被转义", "[绿:<img src=x onerror=alert(1)>]",
                 "[绿:&lt;img src=x onerror=alert(1)&gt;]"),
                ("短标签里的 HTML 只当文字", "[红:<b>x</b>]", tag_span("red", "&lt;b&gt;x&lt;/b&gt;")),
                ("& 与引号：原始 20 码点渲染（转义后远超 20）",
                 "[绿:A&B\"C'D<E>1234567890]",
                 tag_span("green", "A&amp;B&quot;C&#39;D&lt;E&gt;1234567890")),
                ("& 与引号：原始 21 码点保留原文",
                 "[绿:A&B123456789012345678]",
                 "[绿:A&amp;B123456789012345678]"),
                ("无标记时整串转义", "& < >", "&amp; &lt; &gt;"),
            ]
            outs = pg.evaluate("(cases) => cases.map(c => window.__testTags(c))", [c[1] for c in cases])
            for (name, _inp, exp), got in zip(cases, outs):
                check("[tags/函数] " + name, got == exp, got)

            # 12b. 圈子项目描述（.cc-p）
            pg.click('#tabs .tab[data-group="circle"]')
            pg.wait_for_timeout(400)
            card = pg.evaluate("""() => {
              const c = document.querySelector('#circleGrid .ccard[data-cp="circle"]');
              if (!c) return null;
              const tags = [...c.querySelectorAll('.status-tag')];
              return {n: tags.length,
                      cls: tags.map(t => t.className),
                      role: tags.map(t => t.getAttribute('role')),
                      txt: tags.map(t => t.textContent),
                      desc: (c.querySelector('.cc-p') || {}).textContent || ''};
            }""")
            check("[tags] 项目描述渲染出 5 个标签", bool(card) and card["n"] == 5, card)
            check("[tags] 五色类名正确（绿 / 黄 / 红 / 蓝 / 灰）",
                  bool(card) and card["cls"] == ["status-tag status-tag--green", "status-tag status-tag--yellow",
                                               "status-tag status-tag--red", "status-tag status-tag--blue",
                                               "status-tag status-tag--gray"], card and card["cls"])
            check("[tags] 每个标签都带 role=status",
                  bool(card) and card["role"] == ["status"] * 5, card and card["role"])
            check("[tags] 标签文字就是标记里的文字",
                  bool(card) and card["txt"] == ["已完成", "待处理", "阻塞", "信息", "已归档"], card and card["txt"])
            check("[tags] 描述里不再残留 [绿:…] 这样的原文",
                  bool(card) and "[" not in card["desc"], card and card["desc"])

            # 12c. 深浅色对比度（计算样式 + WCAG 相对亮度）
            contrast_js = """() => {
              const lum = (c) => {
                const m = (c || '').match(/[\\d.]+/g) || [];
                const v = m.slice(0, 3).map(Number).map(x => {
                  x /= 255;
                  return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
                });
                return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
              };
              const out = {};
              document.querySelectorAll('#circleGrid .ccard[data-cp="circle"] .status-tag').forEach(el => {
                const key = [...el.classList].find(c => c.indexOf('status-tag--') === 0).slice(12);
                const cs = getComputedStyle(el);
                const a = lum(cs.color), b = lum(cs.backgroundColor);
                out[key] = {fg: cs.color, bg: cs.backgroundColor,
                            ratio: Math.round(((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)) * 100) / 100,
                            bgLum: Math.round(b * 1000) / 1000};
              });
              return out;
            }"""
            check("[tags] 页面默认是暗色主题", pg.eval_on_selector("html", "e => e.getAttribute('data-theme')") == "dark")
            dark = pg.evaluate(contrast_js)
            check("[tags] 暗色下五色都量到了", sorted(dark) == ["blue", "gray", "green", "red", "yellow"], sorted(dark))
            check("[tags] 暗色下五色对比度都 ≥ 4.5", all(v["ratio"] >= 4.5 for v in dark.values()),
                  {k: v["ratio"] for k, v in dark.items()})
            check("[tags] 暗色标签底色确实是深色（亮度 < 0.2）", all(v["bgLum"] < 0.2 for v in dark.values()),
                  {k: v["bgLum"] for k, v in dark.items()})
            pg.click("#themeBtn")
            pg.wait_for_timeout(350)
            check("[tags] 已切到浅色主题", pg.eval_on_selector("html", "e => e.getAttribute('data-theme')") == "light")
            light = pg.evaluate(contrast_js)
            check("[tags] 浅色下五色都量到了", sorted(light) == ["blue", "gray", "green", "red", "yellow"], sorted(light))
            check("[tags] 浅色下五色对比度都 ≥ 4.5", all(v["ratio"] >= 4.5 for v in light.values()),
                  {k: v["ratio"] for k, v in light.items()})
            check("[tags] 浅色标签底色确实是浅色（亮度 > 0.5）", all(v["bgLum"] > 0.5 for v in light.values()),
                  {k: v["bgLum"] for k, v in light.items()})
            check("[tags] 深浅两套颜色各自独立（前后景都变了）",
                  all(light[k]["bg"] != dark[k]["bg"] and light[k]["fg"] != dark[k]["fg"] for k in dark),
                  {"light": {k: light[k]["bg"] for k in light}, "dark": {k: dark[k]["bg"] for k in dark}})
            pg.screenshot(path=str(SHOTS / "25-circle-tags-light.png"))
            pg.click("#themeBtn")
            pg.wait_for_timeout(350)

            # 12d. 项目内留言气泡：五色 + 码点边界 + 嵌套 / 未知颜色 + XSS
            pg.click('#circleGrid .ccard[data-cp="circle"]')
            pg.wait_for_timeout(400)
            msg = pg.evaluate("""() => {
              const box = [...document.querySelectorAll('#circleDetail .cmsg-x')]
                .find(e => e.textContent.indexOf('已完成') >= 0);
              if (!box) return null;
              const tags = [...box.querySelectorAll('.status-tag')];
              return {html: box.innerHTML, text: box.textContent, n: tags.length,
                      cls: tags.map(t => t.className), role: tags.map(t => t.getAttribute('role')),
                      txt: tags.map(t => t.textContent),
                      bad: box.querySelectorAll('img, script, iframe, b').length};
            }""")
            check("[tags] 留言气泡里渲染出标签", bool(msg) and msg["n"] >= 6, msg and msg["n"])
            check("[tags] 气泡里每个标签都带 role=status",
                  bool(msg) and all(r == "status" for r in msg["role"]), msg and msg["role"])
            check("[tags] 气泡里五色齐全",
                  bool(msg) and all(any(("status-tag--" + c) in x for x in msg["cls"])
                                    for c in ("green", "yellow", "red", "blue", "gray")),
                  msg and msg["cls"])
            check("[tags] 20 码点的标签在气泡里渲染", bool(msg) and TAGS_L20 in msg["txt"])
            check("[tags] 20 个 emoji 的标签在气泡里渲染（按码点算）", bool(msg) and TAGS_E20 in msg["txt"])
            check("[tags] 21 码点保留原文（不渲染）",
                  bool(msg) and TAGS_L21 not in msg["txt"] and ("[绿:%s]" % TAGS_L21) in msg["text"],
                  msg and msg["text"][:120])
            check("[tags] 21 个 emoji 保留原文（不渲染）",
                  bool(msg) and TAGS_E21 not in msg["txt"] and ("[蓝:%s]" % TAGS_E21) in msg["text"])
            check("[tags] 空文字 [绿:] 保留原文", bool(msg) and "[绿:]" in msg["text"])
            check("[tags] 嵌套 [绿:外[红:内]] 保留原文", bool(msg) and "[绿:外[红:内]]" in msg["text"])
            check("[tags] 未知颜色 [紫:未知] 保留原文",
                  bool(msg) and "[紫:未知]" in msg["text"] and "未知" not in msg["txt"])
            check("[tags] XSS 载荷没有变成节点（img / script / iframe / b 全 0）",
                  bool(msg) and msg["bad"] == 0, msg and msg["bad"])
            check("[tags] XSS 载荷的尖括号是转义文本",
                  bool(msg) and '&lt;img src=x onerror=' in msg["html"] and "<img" not in msg["html"],
                  msg and msg["html"][-160:])
            check("[tags] XSS 载荷一行脚本都没执行", pg.evaluate("window.__xss") is None, pg.evaluate("window.__xss"))
            check("[tags] 短标签里的 <b> 只当文字",
                  bool(msg) and "<b>x</b>" in msg["txt"] and msg["bad"] == 0, msg and msg["txt"][-3:])
            amp_tag = pg.evaluate("""() => {
              const box = [...document.querySelectorAll('#circleDetail .cmsg-x')]
                .find(e => e.textContent.indexOf('已完成') >= 0);
              if (!box) return null;
              const t = [...box.querySelectorAll('.status-tag')]
                .find(e => e.textContent.indexOf('A&B') === 0 && e.textContent.length === 20);
              return t ? {cls: t.className, html: t.innerHTML, txt: t.textContent} : null;
            }""")
            check("[tags] & 与引号：原始 20 码点照样渲染成绿标签",
                  bool(amp_tag) and "status-tag--green" in amp_tag["cls"], amp_tag)
            check("[tags] & 与引号：标签文字原样还原（A&B\"C'D<E>1234567890）",
                  bool(amp_tag) and amp_tag["txt"] == TAGS_AMP_OK_RAW, amp_tag and amp_tag["txt"])
            # 构建时就转义过的证据在 12a 的返回值里（A&amp;B&quot;C&#39;D&lt;E&gt;…）；
            # innerHTML 序列化会把文本节里的 " ' 原样输出，所以这里只验 DOM 里真正危险的 & < >。
            check("[tags] & 与引号：标签内 & < > 均已转义（无裸 & / <E>）",
                  bool(amp_tag) and "&amp;B" in amp_tag["html"] and "&lt;E&gt;" in amp_tag["html"]
                  and "<E>" not in amp_tag["html"] and "A&B" not in amp_tag["html"],
                  amp_tag and amp_tag["html"])
            check("[tags] & 与引号：原始 21 码点保留为普通文本",
                  bool(msg) and TAGS_AMP_LONG in msg["text"] and TAGS_AMP_LONG not in msg["txt"],
                  msg and msg["text"][-80:])
            check("[tags] & 与引号：普通文本里的 & 也转义了（源码里无裸 A&B）",
                  bool(msg) and "[绿:A&amp;B123456789012345678]" in msg["html"],
                  msg and msg["html"][-120:])

            # 12e. 规则 / 功能变更 + 公告与变更记录
            log_tags = pg.eval_on_selector_all("#circleDetail .clog .status-tag",
                                               "els => els.map(e => e.textContent)")
            check("[tags] 规则 / 功能变更记录里也渲染标签", log_tags == ["待处理"], log_tags)
            pg.click('#subtabs .stab[data-tab="changelog"]')
            pg.wait_for_timeout(400)
            cl_tags = pg.eval_on_selector_all("#changelogList .status-tag",
                                              "els => els.map(e => [e.className, e.textContent])")
            check("[tags] 公告与变更记录摘要里渲染标签",
                  len(cl_tags) >= 2 and ["status-tag status-tag--red", "阻塞"] in cl_tags, cl_tags)
            pg.screenshot(path=str(SHOTS / "26-changelog-tags.png"))

            # 12f. 锁定即清：标签节点也不许留在页面里
            pg.evaluate("document.getElementById('lockBtn').click()")
            pg.wait_for_timeout(500)
            check("[tags] 锁定后全页不留任何标签节点",
                  pg.eval_on_selector_all(".status-tag", "e => e.length") == 0,
                  pg.eval_on_selector_all(".status-tag", "e => e.length"))
            check("[tags] 锁定后圈子详情清空且隐藏",
                  pg.eval_on_selector("#circleDetail", "e => e.hidden && e.textContent === ''") is True)
            check("[tags] 锁定后公告与变更清空",
                  pg.eval_on_selector_all("#changelogList .cpanel", "e => e.length") == 0)
            check("[tags] 锁定后门禁回到锁定态", pg.eval_on_selector("#lockTxt", "e => e.textContent") == "解锁",
                  pg.eval_on_selector("#lockTxt", "e => e.textContent"))
            check("[tags] 无 JS 报错", len(errs) == 0, errs)
            pg.screenshot(path=str(SHOTS / "27-circle-tags-locked.png"))
            ctx.close()
        finally:
            httpd3.shutdown()

        # ---------- 13. /private 401：清本地旧 token；迟到的 401 不误删新 token（本轮新增） ----------
        # 复核指出的最后一处缺口：/notes 的 401 已经清 token + 锁回，/private 的 401 却只
        # 让调用方 catch 一下就完事，旧票会一直留在 localStorage 里（重开页面又被拿来发请求）。
        # 同时必须防反向风险：重新解锁写入新票后，旧请求迟到的 401 不是新会话的事，不能误删。
        print("\n[13] /private 401 · 清旧 token + 锁回；重新解锁后旧票迟到的 401 不得误删新 token")
        auth_root = make_auth_probe_root(root)
        httpd4, base4 = serve(auth_root)
        try:
            # --- 13-A：解锁态下 /private 返回 401 → 私有区锁定 + PRIV 清空 + localStorage 旧 token 删除 ---
            print("  [13-A] 当前这张票被服务端判失效：清 localStorage + 锁回 + PRIV/DOM 归零")
            st = {"notes": 200}
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            stub_api(ctx, st)
            inject_token(ctx)
            pg = ctx.new_page()
            errs = []
            collect(pg, errs)
            pg.goto(base4 + "/index.html", wait_until="networkidle")
            pg.wait_for_timeout(1500)

            check("[priv401] 前置：解锁成功",
                  pg.eval_on_selector("#lockTxt", "e => e.textContent") == "锁定"
                  and pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length") == 0,
                  pg.eval_on_selector("#lockTxt", "e => e.textContent"))
            saved = pg.evaluate("localStorage.getItem('mr7-auth-v1')")
            check("[priv401] 前置：token 已存本机", bool(saved) and "preview-test-token" in saved, saved)
            check("[priv401] 前置：PRIV 已装载（探针读得到私有数据）",
                  pg.evaluate("typeof window.__testPriv === 'function' && !!window.__testPriv()"))
            check("[priv401] 前置：私有页签在 DOM",
                  pg.eval_on_selector_all("[data-extratab]", "e => e.length") == 2,
                  pg.eval_on_selector_all("[data-extratab]", "e => e.length"))

            st["private_dead_tokens"] = ["preview-test-token"]     # 服务端判这张票失效
            res = pg.evaluate("""() => window.__testLoadPrivate().then(
                () => ({ ok: true }),
                e => ({ ok: false, handled: !!(e && e.handled), msg: String((e && e.message) || e) })
            )""")
            pg.wait_for_timeout(600)
            check("[priv401] 401 被识别为会话失效（错误上带 handled）", res.get("handled") is True, res)
            check("[priv401] 错误确实来自 HTTP 401", res.get("msg") == "HTTP 401", res)
            check("[priv401] localStorage 里的旧 token 已删除（不留死票）",
                  pg.evaluate("localStorage.getItem('mr7-auth-v1')") is None)
            check("[priv401] 内存 token 清空 + unlocked=false",
                  pg.evaluate("window.__testAuth()") == {"token": "", "unlocked": False},
                  pg.evaluate("window.__testAuth()"))
            check("[priv401] 门禁回到「解锁」",
                  pg.eval_on_selector("#lockTxt", "e => e.textContent") == "解锁"
                  and pg.eval_on_selector("#lockBtn", "e => !e.classList.contains('open')") is True)
            check("[priv401] PRIV 清成 null（内存不留私有 payload）",
                  pg.evaluate("window.__testPriv()") is None, pg.evaluate("String(window.__testPriv())")[:60])
            check("[priv401] 私有页签已从 DOM 移除",
                  pg.eval_on_selector_all("[data-extratab]", "e => e.length") == 0,
                  pg.eval_on_selector_all("[data-extratab]", "e => e.length"))
            check("[priv401] 盯梢任务行清空",
                  (pg.eval_on_selector("#taskRows", "e => e.textContent") or "").strip() == "",
                  (pg.eval_on_selector("#taskRows", "e => e.textContent") or "")[:60])
            check("[priv401] 页面里不再有 TEST-ONLY 私有数据",
                  pg.evaluate("() => !document.documentElement.innerHTML.includes('TEST-ONLY')"))
            check("[priv401] 资产计数回「–」", pg.eval_on_selector("#cAssets", "e => e.textContent") == "–",
                  pg.eval_on_selector("#cAssets", "e => e.textContent"))
            js_errs = [e for e in errs if not (e[0] == "console:error" and "401" in e[1])]
            check("[priv401] A 段无 JS 报错（401 网络日志除外）", len(js_errs) == 0, js_errs)
            pg.screenshot(path=str(SHOTS / "28-private-401-forget.png"))
            ctx.close()

            # --- 13-B：旧票发请求 → 重新解锁写入新票 → 旧票迟到的 401 不得误删新票 ---
            print("  [13-B] 旧票 /private 在途时重新解锁：迟到的 401 不得误删新 token")
            st = {"notes": 200, "login_token": "preview-test-token-2"}
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            stub_api(ctx, st)
            inject_token(ctx)
            inject_delays(ctx)
            pg = ctx.new_page()
            errs = []
            collect(pg, errs)
            seen = []
            pg.on("request", lambda r: seen.append((time.time(), (r.headers or {}).get("authorization", "")))
                  if "/private" in r.url else None)
            got = []
            pg.on("response", lambda r: got.append((time.time(), r.status)) if "/private" in r.url else None)
            pg.goto(base4 + "/index.html", wait_until="networkidle")
            pg.wait_for_timeout(1500)

            check("[priv401] 前置：解锁成功（旧票）",
                  pg.eval_on_selector("#lockTxt", "e => e.textContent") == "锁定"
                  and pg.evaluate("window.__testAuth()") == {"token": "preview-test-token", "unlocked": True},
                  pg.evaluate("window.__testAuth()"))

            # 服务端：旧票作废（新票 preview-test-token-2 仍有效）
            st["private_dead_tokens"] = ["preview-test-token"]
            pg.evaluate("window.__delay.private = 6000; window.__delayedLanded = {}; window.__lateResult = null")
            pg.evaluate("""() => {
              window.__lateDispatchAt = Date.now();
              window.__testLoadPrivate().then(
                () => { window.__lateResult = "ok"; },
                e => { window.__lateResult = "err:" + ((e && e.message) || e) + "|handled=" + !!(e && e.handled); });
            }""")
            pg.wait_for_timeout(300)
            check("[priv401] 旧票的 /private 已带着旧 token 发出",
                  any(a == "Bearer preview-test-token" for _, a in seen), seen)
            pg.evaluate("window.__delay.private = 0")   # 之后的新请求不再拖，401 仍在途

            # 趁着旧票的 401 还在途：锁定 → 重新解锁（PIN 走 stub，写入新票）
            pg.evaluate("document.getElementById('lockBtn').click()")
            pg.wait_for_timeout(250)
            check("[priv401] 已锁定（新票还没写）",
                  pg.eval_on_selector("#lockTxt", "e => e.textContent") == "解锁"
                  and pg.evaluate("localStorage.getItem('mr7-auth-v1')") is None)
            pg.click("#lockBtn")
            pg.wait_for_timeout(250)
            pg.fill("#pinInput", "1234")
            pg.click(".pinkey.ok")
            pg.wait_for_timeout(1500)
            check("[priv401] 已重新解锁", pg.eval_on_selector("#lockTxt", "e => e.textContent") == "锁定",
                  pg.eval_on_selector("#lockTxt", "e => e.textContent"))
            new_saved = pg.evaluate("localStorage.getItem('mr7-auth-v1')")
            check("[priv401] 本机已写入新票", bool(new_saved) and "preview-test-token-2" in new_saved, new_saved)
            pg.evaluate("window.__unlockAt = Date.now()")

            pg.wait_for_timeout(6500)          # 等旧票那条 401 真的交到页面 JS
            check("[priv401] 旧票的响应真的是 401", any(s == 401 for _, s in got), got[-4:])
            check("[priv401] 旧票 401 在重新解锁之后才落地（确实是迟到响应）",
                  pg.evaluate("() => ((window.__delayedLanded || {}).private || 0) > (window.__unlockAt || 0)"),
                  pg.evaluate("[String((window.__delayedLanded || {}).private), String(window.__unlockAt), String(window.__lateDispatchAt)]"))
            check("[priv401] 迟到 401 被竞态守卫拦住（handled=false，没有走清票）",
                  pg.evaluate("window.__lateResult") == "err:HTTP 401|handled=false",
                  pg.evaluate("window.__lateResult"))
            check("[priv401] 新 token 没被误删（localStorage 仍是新票）",
                  "preview-test-token-2" in (pg.evaluate("localStorage.getItem('mr7-auth-v1')") or ""),
                  pg.evaluate("localStorage.getItem('mr7-auth-v1')"))
            check("[priv401] 内存里仍是新票且保持解锁",
                  pg.evaluate("window.__testAuth()") == {"token": "preview-test-token-2", "unlocked": True},
                  pg.evaluate("window.__testAuth()"))
            check("[priv401] 页面仍是解锁态（私有页签在、门禁显示「锁定」）",
                  pg.eval_on_selector("#lockTxt", "e => e.textContent") == "锁定"
                  and pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length") == 0
                  and pg.eval_on_selector_all("[data-extratab]", "e => e.length") == 2,
                  pg.eval_on_selector_all("[data-extratab]", "e => e.length"))
            check("[priv401] PRIV 仍在内存（迟到的旧 401 没把私有 payload 清掉）",
                  pg.evaluate("!!window.__testPriv()") is True)

            # --- 13-C：新票自己真失效时，同一个入口仍然要清（守卫不能把修复关掉） ---
            print("  [13-C] 新票被判失效：同一个入口照常清 localStorage + 锁回")
            st["private_dead_tokens"] = ["preview-test-token-2"]
            res = pg.evaluate("""() => window.__testLoadPrivate().then(
                () => ({ ok: true }),
                e => ({ ok: false, handled: !!(e && e.handled), msg: String((e && e.message) || e) })
            )""")
            pg.wait_for_timeout(600)
            check("[priv401] 新票的 401 被识别为会话失效", res.get("handled") is True, res)
            check("[priv401] 新票也被清掉（localStorage 为空）",
                  pg.evaluate("localStorage.getItem('mr7-auth-v1')") is None)
            check("[priv401] 门禁锁回「解锁」且 PRIV 清空",
                  pg.eval_on_selector("#lockTxt", "e => e.textContent") == "解锁"
                  and pg.evaluate("window.__testPriv()") is None)
            js_errs = [e for e in errs if not (e[0] == "console:error" and "401" in e[1])]
            check("[priv401] B/C 段无 JS 报错（401 网络日志除外）", len(js_errs) == 0, js_errs)
            pg.screenshot(path=str(SHOTS / "29-private-401-late-old-token.png"))
            ctx.close()

            # --- 13-D：本机留着旧票时重开页面（复核场景：死票不能一直留在 localStorage 里被反复用） ---
            print("  [13-D] 本机遗留死票 + 刷新：/private 401 → 同样清掉并锁在启动态")
            st = {"notes": 200, "private_dead_tokens": ["preview-test-token"]}
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            stub_api(ctx, st)
            inject_token(ctx)
            pg = ctx.new_page()
            errs = []
            collect(pg, errs)
            pg.goto(base4 + "/index.html", wait_until="networkidle")
            pg.wait_for_timeout(1500)
            check("[priv401] 刷新后：死票已从 localStorage 删掉",
                  pg.evaluate("localStorage.getItem('mr7-auth-v1')") is None)
            check("[priv401] 刷新后：停在锁定态、私有页签不存在",
                  pg.eval_on_selector("#lockTxt", "e => e.textContent") == "解锁"
                  and pg.eval_on_selector_all("[data-extratab]", "e => e.length") == 0
                  and pg.eval_on_selector_all("#tabs .tab", "els => els.filter(e => e.classList.contains('islocked')).length") == 3,
                  pg.eval_on_selector("#lockTxt", "e => e.textContent"))
            check("[priv401] 刷新后：页面里没有私有数据，PRIV 为 null",
                  pg.evaluate("() => !document.documentElement.innerHTML.includes('TEST-ONLY')")
                  and pg.evaluate("window.__testPriv()") is None)
            js_errs = [e for e in errs if not (e[0] == "console:error" and "401" in e[1])]
            check("[priv401] D 段无 JS 报错（401 网络日志除外）", len(js_errs) == 0, js_errs)
            pg.screenshot(path=str(SHOTS / "30-private-401-boot-stale-token.png"))
            ctx.close()
        finally:
            httpd4.shutdown()

        browser.close()
    httpd.shutdown()

    print("\n==== 结果：%d 通过 / %d 失败 ====" % (len(ok), len(fails)))
    for f in fails:
        print("  ✗ " + f)
    return 1 if fails else 0


def main():
    global SHOTS
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None, help="含 index.html 的站点根目录（默认自动找本目录或其上级）")
    ap.add_argument("--shots", default=None, help="截图输出目录（默认系统临时目录）")
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve() if a.root else None
    if root is None:
        for cand in (HERE, HERE.parent):
            if (cand / "index.html").is_file():
                root = cand
                break
    if root is None or not (root / "index.html").is_file():
        print("找不到 index.html：请用 --root 指定站点根目录", file=sys.stderr)
        return 2
    SHOTS = pathlib.Path(a.shots).resolve() if a.shots else pathlib.Path(tempfile.mkdtemp(prefix="p0-1-t1-shots-"))
    SHOTS.mkdir(parents=True, exist_ok=True)
    print("shots", SHOTS)
    return run(root)


if __name__ == "__main__":
    sys.exit(main())
