#!/usr/bin/env python3
"""P0-1 / T1 本地实测：起本地静态服务 → 无头 Chromium 实际加载 → 断言 + 截图。

不连任何外部服务：api.l37.loc.cc 的请求被本地 stub 掉，room.l37.loc.cc 也 stub；
feed.json / macro.json / echarts 全走同目录本地文件。

用法（在仓库根或任意目录都行）：
    python3 scripts/test_p0_1_t1.py                 # 自动找含 index.html 的目录当站点根
    python3 scripts/test_p0_1_t1.py --root . --shots /tmp/p0-1-t1-shots

覆盖：
  [1] 未解锁（公开页面）· 桌面 1440x900 + 资讯流筛选回归
  [2] 未解锁 · 窄屏 390x844
  [3] 解锁态（本机注入测试用 token + stub 私有数据）· 圈子原型 / 公告 / 我的各页
  [4] 401 回归：会话失效 → 立刻锁上 + 私有 DOM 归零（本轮新增）

脚本里没有任何真实 PIN、token、账号或私人数据：解锁用的是测试副本里的假 token，
私有数据全部是标注 TEST-ONLY 的假值。
"""
import argparse
import functools
import http.server
import json
import pathlib
import socketserver
import tempfile
import threading
import sys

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

    state["notes"] 控制 GET /notes 的状态码：200 = 正常返回空备注；401 = 会话已失效。
    """
    def handler(route):
        url = route.request.url
        if "api.l37.loc.cc" in url:
            if "/auth/status" in url:
                body = {"ok": True, "locked": False, "exp": 0}
            elif "/private" in url:
                body = PRIV_STUB
            elif "/notes" in url:
                code = int(state.get("notes", 200))
                if code != 200:
                    route.fulfill(status=code, content_type="application/json",
                                  body=json.dumps({"ok": False, "error": "unauthorized"}))
                    return
                body = {"ok": True, "notes": {}}
            else:
                body = {"ok": True}
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
            return
        route.fulfill(status=200, content_type="text/html", body="<body>stub</body>")
    ctx.route("**/api.l37.loc.cc/**", handler)
    ctx.route("https://room.l37.loc.cc/**", handler)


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
            check("[%s] 项目墙 6 张卡" % label, len(cards) == 6, cards)
            if label == "desktop":
                pg.screenshot(path=str(SHOTS / "10-desktop-circle-wall.png"))
            else:
                pg.screenshot(path=str(SHOTS / "12-mobile-circle-wall.png"))

            # 筛选
            pg.click('#circleChips [data-cf="shared"]')
            pg.wait_for_timeout(250)
            n_shared = pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length")
            check("[%s] 共同项目筛选 5" % label, n_shared == 5, n_shared)
            pg.click('#circleChips [data-cf="own"]')
            pg.wait_for_timeout(250)
            check("[%s] 我的项目筛选 1" % label, pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length") == 1)
            pg.click('#circleChips [data-cf="done"]')
            pg.wait_for_timeout(250)
            check("[%s] 已完成筛选 1" % label, pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length") == 1)
            pg.click('#circleChips [data-cf="all"]')
            pg.wait_for_timeout(250)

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
        check("[401] 前置：圈子项目卡已在 DOM", pg.eval_on_selector_all("#circleGrid .ccard", "e => e.length") == 6)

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
