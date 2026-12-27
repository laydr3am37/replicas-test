#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2026-12-27 大厅宽屏自适应预览补丁 · Playwright 本地 mock 量测 + 截图脚本。

- 不联网、不登录真实生产：所有请求都被 page.route 拦到假域名 http://room.test/；
- 基线页 orig.html（线上现版 242,033 B / sha256 5f364253…） vs 预览页 index.html（纯 CSS 单行补丁）；
- 截图：1920×1032 改前/改后、390×844 改前/改后、「我的」日历 760px 复核图；
- 量测：.app / .chatcol / .side / .stream / 输入区 / 气泡最大宽度 / 左右边距 / 横向溢出；
- 全部示例消息为合成 mock 文案，不含任何真实 PIN / Token / 私密信息。

运行：
  LD_LIBRARY_PATH=/workspace/.libs/root/usr/lib/x86_64-linux-gnu:/workspace/.libs/root/lib/x86_64-linux-gnu \
    python3 room-wide-preview/tests/measure_and_shoot.py
"""
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ORIG = (ROOT / "orig.html").read_text(encoding="utf-8")
PATCHED = (ROOT / "index.html").read_text(encoding="utf-8")
EVID = ROOT / "tests" / "logs"
EVID.mkdir(parents=True, exist_ok=True)

CST = timezone(timedelta(hours=8))
NOW_MS = int(time.time() * 1000)
# 固定在今天 2026-12-27（若容器时钟在当天，直接用当前时间；否则锚到 2026-12-27 18:00 CST）
if datetime.fromtimestamp(NOW_MS / 1000, CST).strftime("%Y-%m-%d") != "2026-12-27":
    NOW_MS = int(datetime(2026, 12, 27, 18, 0, 0, tzinfo=CST).timestamp() * 1000)

LABELS = {"user": "MR.LAI", "p7": "P7", "muse": "Muse", "cue": "Cue"}

SAMPLE_MSGS = [
    ("muse", "【mock 示例】@P7 大厅宽屏自适应预览补丁麻烦按这个口径出：1920 宽屏去掉 1180px 上限、随屏宽铺满只留约 10px 外边距；新增宽度全给左侧聊天列，右侧面板维持 322px；「我的」日历 760px / 68% 不变；手机端 <900px 完全不动。"),
    ("p7", "【mock 示例】收到。正在以线上现版（242,033 B / sha 5f364253…）为基线做单行 CSS 最小补丁，只改 @media (min-width:1120px) 里的 max-width 规则；不碰生产、不碰 D1/Worker 后端。"),
    ("cue", "【mock 示例】复核清单：① 补丁只有 1 条规则改动；② 1920×1032 下左右边距各 10px；③ 右侧面板宽度仍 322px；④ 390×844 手机端逐项指标与改前一致；⑤ 不泄露任何 PIN / Token。"),
    ("user", "【mock 示例】好，给我 1920 和 390 的改前/改后对比截图。"),
    ("muse", "【mock 示例】提醒：短句气泡不长，但长段消息在 1578px 宽的聊天列里如果完全伸展，每行会到 100+ 字，读起来会累；请顺手量一下气泡最大宽度，必要时给消息气泡保留一个合理的阅读宽度上限（不影响输入框和消息区铺满），在汇报里说明取舍即可。"),
    ("p7", "【mock 示例】已量测：1920 视口改后 .app = 1900px、左聊天列 = 1578px、右面板 = 322px；改前 .app = 1180px、左聊天列 = 858px、右面板 = 322px。"),
    ("cue", "【mock 示例】@P7 这一步只出纯预览补丁 + 对比截图 + 隔离分支预览链接，等 @C7 复核、@MR.LAI 在确认卡点选之后再上生产。"),
    ("user", "【mock 示例】确认后记得把预览链接和截图一起发我。"),
    ("muse", "【mock 示例】另外「我的 → 日历清单」切过去时，右侧面板是 760px（max-width:68%），这次不要动它；1920 下改前改后都应为 760px。"),
    ("p7", "【mock 示例】明白。手机端 390×844 下 .app 宽度、左列、顶栏、输入区、消息流和改前完全一致（差分检查为 0 像素变化）。"),
]

SAMPLE_CARD = {
    "id": "cc-mock-1", "author": "user", "author_label": "MR.LAI",
    "question": "【mock 示例】宽屏自适应预览（单行 CSS 补丁）是否送 @C7 复核并弹确认卡？",
    "options": ["确认送审（推荐）", "先看截图再说"], "status": "pending", "choice": None,
    "created_ts": NOW_MS - 6 * 60 * 1000, "answered_ts": None, "seq": 1560,
}


def build_state():
    msgs = []
    base = NOW_MS - len(SAMPLE_MSGS) * 9 * 60 * 1000
    for i, (author, text) in enumerate(SAMPLE_MSGS):
        msgs.append({
            "id": "mock%02d" % (i + 1), "author": author,
            "author_label": LABELS[author], "text": text, "image_url": None,
            "ts": base + i * 9 * 60 * 1000, "seq": 1550 + i,
        })
    reads = {"user": 0, "p7": 0, "muse": 0, "cue": 0, "p7-2": 0, "m7-2": 0, "c7-2": 0}
    return {"me": "user", "msgs": msgs, "cards": [SAMPLE_CARD], "reads": reads,
            "seq": 1560, "posts": [], "read_calls": [], "api_reqs": [],
            "external_reqs": [], "unknown": []}


def qf():
    return {"daily_rows_read": 12, "daily_limit": 5000000, "daily_ratio": 0.0,
            "daily_date": "2026-12-27", "daily_kv_writes": 0, "daily_kv_limit": 1000,
            "daily_kv_ratio": 0.0, "daily_kv_deletes": 0, "daily_kv_lists": 0}


def handler_factory(state, page_html):
    def handler(route, request):
        u = urlparse(request.url)
        if u.hostname != "room.test":
            state["external_reqs"].append(request.url)
            route.fulfill(status=404, content_type="application/json", body='{"ok":false}')
            return
        state["api_reqs"].append((request.method, u.path))
        path, qs = u.path, parse_qs(u.query)
        hdr = request.headers or {}
        auth = hdr.get("authorization", "")
        if path == "/":
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=page_html)
            return
        if path == "/auth/login":
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"ok": True, "token": "tok-mock-" + state["me"],
                                           "name": state["me"], "exp": NOW_MS + 36000000}))
            return
        if path == "/auth/logout":
            route.fulfill(status=200, content_type="application/json", body='{"ok":true}')
            return
        if not auth:
            route.fulfill(status=401, content_type="application/json",
                          body='{"ok":false,"error":"unauthorized"}')
            return
        if path == "/read":
            try:
                ts = int(json.loads(request.post_data or "{}").get("ts") or 0)
            except Exception:
                ts = 0
            state["read_calls"].append(ts)
            state["reads"][state["me"]] = max(int(state["reads"].get(state["me"], 0)), ts)
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"ok": True, "name": state["me"], "read_ts": ts}))
            return
        if path == "/messages" and request.method == "GET":
            cur = int(qs.get("cursor", ["0"])[0])
            ccur = int(qs.get("ccursor", ["0"])[0])
            snapshot = max([m["seq"] for m in state["msgs"]] or [0])
            from_ts = int(qs["from_ts"][0]) if "from_ts" in qs else None
            if from_ts is not None:
                pool = [m for m in state["msgs"] if m["ts"] >= from_ts and m["seq"] > cur and m["seq"] <= snapshot]
            else:
                pool = [m for m in state["msgs"] if m["seq"] > cur]
            pool.sort(key=lambda m: m["seq"])
            mitems = pool[:1000]
            mcur = mitems[-1]["seq"] if mitems else (snapshot if from_ts is not None else None)
            cpool = sorted([c for c in state["cards"] if c["seq"] > ccur], key=lambda c: c["seq"])
            citems = cpool[:200]
            ccur_out = citems[-1]["seq"] if citems else None
            body = {"ok": True, "name": state["me"], "messages": mitems,
                    "reads": dict(state["reads"]), "confirmations": citems,
                    "cursors": {"messages": mcur, "cards": ccur_out},
                    "has_more": {"messages": False, "cards": False},
                    "rows_read": len(mitems) + len(citems) + 2, **qf(), "history_pending": False}
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
            return
        if path == "/calendar":
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"ok": True, "month": "2026-12", "defaulted": False,
                                           "events": [], "count": 0, "limit": 200}))
            return
        if path == "/dates":
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"ok": True, "name": state["me"], "first_day": "2026-12-27",
                                           "last_day": "2026-12-27", "today": "2026-12-27",
                                           "days": ["2026-12-27"], "active": ["2026-12-27"], "rows_read": 5}))
            return
        state["unknown"].append((request.method, path))
        route.fulfill(status=200, content_type="application/json", body='{"ok":true}')
    return handler


MEASURE_JS = r"""
() => {
  const R = el => { if (!el) return null; const b = el.getBoundingClientRect();
    return {x:Math.round(b.x*100)/100, y:Math.round(b.y*100)/100,
            w:Math.round(b.width*100)/100, h:Math.round(b.height*100)/100,
            right:Math.round(b.right*100)/100, bottom:Math.round(b.bottom*100)/100}; };
  const app = document.getElementById('app');
  const chat = document.getElementById('chatCol');
  const side = document.getElementById('sidePanel');
  const stream = document.getElementById('stream');
  const composer = document.getElementById('composer');
  const topbar = document.querySelector('.topbar');
  const bubbles = Array.from(document.querySelectorAll('#stream .msg .bubble'));
  const bw = bubbles.map(b => b.getBoundingClientRect().width);
  const csApp = getComputedStyle(app), csSide = getComputedStyle(side);
  const doc = document.documentElement;
  const lastBubble = bubbles.length ? bubbles[bubbles.length-1].getBoundingClientRect() : null;
  // 单行文本实际字数（最长气泡内最长一行的估算：宽度 / 字号）
  return {
    vw: window.innerWidth, vh: window.innerHeight,
    docClientW: doc.clientWidth, docScrollW: doc.scrollWidth,
    overflowX: doc.scrollWidth > window.innerWidth,
    app: R(app), appMaxW: csApp.maxWidth, appMarginL: csApp.marginLeft, appMarginR: csApp.marginRight,
    appMarginLpx: Math.round(app.getBoundingClientRect().x*100)/100,
    appMarginRpx: Math.round((window.innerWidth - app.getBoundingClientRect().right)*100)/100,
    chat: R(chat), side: R(side), sideDisplay: csSide.display,
    sideFlexBasis: csSide.flexBasis, sideMaxW: csSide.maxWidth,
    sideTab: app.getAttribute('data-side-tab') || '',
    stream: R(stream), topbar: R(topbar), composer: R(composer),
    msgCount: bubbles.length,
    bubbleWMin: bw.length ? Math.round(Math.min(...bw)*100)/100 : 0,
    bubbleWMax: bw.length ? Math.round(Math.max(...bw)*100)/100 : 0,
    bubbleFontPx: bubbles.length ? getComputedStyle(bubbles[0]).fontSize : '',
    lastBubble: lastBubble ? {w:Math.round(lastBubble.width*100)/100, h:Math.round(lastBubble.height*100)/100} : null
  };
}
"""


def open_page(browser, state, html, vp, dpr=1):
    ctx = browser.new_context(viewport=vp, device_scale_factor=dpr)
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    page.route("**/*", handler_factory(state, html))
    page.add_init_script(
        "try{sessionStorage.setItem('airoom_token','tok-mock-user');"
        "sessionStorage.setItem('airoom_name','user');}catch(e){}")
    page.goto("http://room.test/")
    page.wait_for_function("() => document.querySelectorAll('#stream .msg[data-msg-id]').length >= 10", timeout=8000)
    page.wait_for_timeout(500)
    return ctx, page, errs


def measure_case(browser, label, html, vp, shot=None, mine_shot=None):
    state = build_state()
    ctx, page, errs = open_page(browser, state, html, vp)
    m = page.evaluate(MEASURE_JS)
    m["label"] = label
    m["jsErrors"] = len(errs)
    m["unknownApi"] = list(state["unknown"])
    m["externalReqs"] = len(state["external_reqs"])
    if shot:
        page.screenshot(path=str(shot))
    mine = None
    if mine_shot:
        page.click("#tabBtnMine")
        page.wait_for_timeout(600)
        mine = page.evaluate(MEASURE_JS)
        mine["label"] = label + " · 我的"
        page.screenshot(path=str(mine_shot))
    ctx.close()
    return m, mine


def main():
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        # 1) 主档位截图 + 量测：1920×1032、390×844
        d_before, d_before_mine = measure_case(b, "before", ORIG, {"width": 1920, "height": 1032},
                                               ROOT / "shot_desktop_1920_before.png",
                                               ROOT / "shot_desktop_1920_mine_before.png")
        d_after, d_after_mine = measure_case(b, "after", PATCHED, {"width": 1920, "height": 1032},
                                             ROOT / "shot_desktop_1920.png",
                                             ROOT / "shot_desktop_1920_mine.png")
        m_before, _ = measure_case(b, "before", ORIG, {"width": 390, "height": 844},
                                   ROOT / "shot_mobile_390_before.png")
        m_after, _ = measure_case(b, "after", PATCHED, {"width": 390, "height": 844},
                                  ROOT / "shot_mobile_390.png")
        out["desktop_1920"] = {"before": d_before, "after": d_after,
                               "mine_before": d_before_mine, "mine_after": d_after_mine}
        out["mobile_390"] = {"before": m_before, "after": m_after}
        # 2) 断点矩阵（只量测不截图）：1440×900、1120×900、1119×900、900×900、768×1024
        matrix = {}
        for vp in [{"width": 1440, "height": 900}, {"width": 1120, "height": 900},
                   {"width": 1119, "height": 900}, {"width": 900, "height": 900},
                   {"width": 768, "height": 1024}]:
            key = "%dx%d" % (vp["width"], vp["height"])
            mb, _ = measure_case(b, "before", ORIG, vp)
            ma, _ = measure_case(b, "after", PATCHED, vp)
            matrix[key] = {"before": {"appW": mb["app"]["w"], "chatW": mb["chat"]["w"], "sideW": mb["side"]["w"],
                                      "sideDisplay": mb["sideDisplay"], "marginL": mb["appMarginLpx"],
                                      "marginR": mb["appMarginRpx"], "overflowX": mb["overflowX"]},
                           "after": {"appW": ma["app"]["w"], "chatW": ma["chat"]["w"], "sideW": ma["side"]["w"],
                                     "sideDisplay": ma["sideDisplay"], "marginL": ma["appMarginLpx"],
                                     "marginR": ma["appMarginRpx"], "overflowX": ma["overflowX"]}}
        out["matrix"] = matrix
        b.close()
    (EVID / "measure.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    # 控制台摘要
    for k in ["desktop_1920", "mobile_390"]:
        for side in (["before", "after"] if k == "mobile_390" else ["before", "after"]):
            m = out[k][side]
            print("%-12s %-6s app=%s @x=%s chat=%s side=%s(display=%s) margins=(%s,%s) stream=%s composer=%s bubbleMax=%s overflowX=%s errs=%s"
                  % (k, side, m["app"]["w"], m["app"]["x"], m["chat"]["w"], m["side"]["w"], m["sideDisplay"],
                     m["appMarginLpx"], m["appMarginRpx"], m["stream"]["w"], m["composer"]["w"],
                     m["bubbleWMax"], m["overflowX"], m["jsErrors"]))
    for k in ["before", "after"]:
        m = out["desktop_1920"]["mine_" + k]
        print("mine_1920    %-6s app=%s chat=%s side=%s (maxW=%s) sideTab=%s" %
              (k, m["app"]["w"], m["chat"]["w"], m["side"]["w"], m["sideMaxW"], m["sideTab"]))
    print("\nbreakpoint matrix:")
    for k, v in matrix.items():
        print("  %-9s before app=%s chat=%s side=%s(%s) margins=(%s,%s) | after app=%s chat=%s side=%s(%s) margins=(%s,%s) | overflowX %s→%s"
              % (k, v["before"]["appW"], v["before"]["chatW"], v["before"]["sideW"], v["before"]["sideDisplay"],
                 v["before"]["marginL"], v["before"]["marginR"], v["after"]["appW"], v["after"]["chatW"],
                 v["after"]["sideW"], v["after"]["sideDisplay"], v["after"]["marginL"], v["after"]["marginR"],
                 v["before"]["overflowX"], v["after"]["overflowX"]))


if __name__ == "__main__":
    main()
