#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2026-12-27 大厅宽屏自适应预览补丁 · Playwright 布局断言（本地 mock，不联网）。

证据：tests/logs/ui_layout_assert.log
- 1920×1032 改前：.app=1180 / 左右各 370（合计 740px 黑边，复现 MR.LAI 截图）
- 1920×1032 改后：.app=1900 / 左右各 10 / 左聊天列=1576 / 右面板=322 / 输入区=1576
- 「我的」日历：改前改后右面板均 760px（max-width:68% 未动）
- 390×844 手机端：改前改后 833 个元素逐元素 rect/样式 0 差异
- 断点矩阵：1440 / 1120 铺满留 10px；1119 / 900 / 768 改前=改后
- 零横向溢出、零 JS 报错、零外部请求
"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_and_shoot as m  # noqa: E402

SNAP_JS = r"""
() => Array.from(document.querySelectorAll('body *')).map((el,i)=>{
  const r=el.getBoundingClientRect(); const cs=getComputedStyle(el);
  const cn = (el.className && el.className.baseVal!==undefined) ? el.className.baseVal : (el.className||'');
  return [i, el.tagName, el.id||'', cn, Math.round(r.x*100)/100, Math.round(r.y*100)/100,
          Math.round(r.width*100)/100, Math.round(r.height*100)/100, cs.display, cs.maxWidth,
          cs.marginLeft, cs.marginRight, cs.fontSize].join('|');
})
"""

PASS = 0
FAIL = 0
LOG = []


def ok(cond, name, extra=""):
    global PASS, FAIL
    line = ("ok   " if cond else "FAIL ") + name + ("  [" + extra + "]" if extra else "")
    print(line)
    LOG.append(line)
    PASS += 1 if cond else 0
    FAIL += 0 if cond else 1


def run(browser, html, vp, snap=False):
    state = m.build_state()
    ctx, page, errs = m.open_page(browser, state, html, vp)
    r = page.evaluate(m.MEASURE_JS)
    r["jsErrors"] = len(errs)
    r["externalReqs"] = len(state["external_reqs"])
    r["unknownApi"] = list(state["unknown"])
    s = page.evaluate(SNAP_JS) if snap else None
    ctx.close()
    return r, s, errs, state


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])

        # ---- 1920×1032 ----
        rb, _, eb, sb = run(b, m.ORIG, {"width": 1920, "height": 1032})
        ra, _, ea, sa = run(b, m.PATCHED, {"width": 1920, "height": 1032})
        ok(rb["app"]["w"] == 1180 and rb["chat"]["w"] == 856 and rb["side"]["w"] == 322,
           "D1 改前 1920：.app=1180 / 聊天列=856 / 右面板=322（基准复现）",
           "app=%s chat=%s side=%s" % (rb["app"]["w"], rb["chat"]["w"], rb["side"]["w"]))
        ok(rb["appMarginLpx"] + rb["appMarginRpx"] == 740,
           "D2 改前左右黑边合计 740px（= MR.LAI 截图）", "%s+%s" % (rb["appMarginLpx"], rb["appMarginRpx"]))
        ok(ra["app"]["w"] == 1900 and ra["app"]["x"] == 10 and ra["appMarginRpx"] == 10,
           "D3 改后 1920：.app=1900，左右边距各 10px", "app=%s x=%s mL=%s mR=%s" % (ra["app"]["w"], ra["app"]["x"], ra["appMarginLpx"], ra["appMarginRpx"]))
        ok(ra["chat"]["w"] == 1576 and ra["stream"]["w"] == 1576 and ra["composer"]["w"] == 1576 and ra["topbar"]["w"] == 1576,
           "D4 改后新增宽度全给左聊天列：聊天列/消息区/顶栏/输入区均 1576px",
           "chat=%s stream=%s topbar=%s composer=%s" % (ra["chat"]["w"], ra["stream"]["w"], ra["topbar"]["w"], ra["composer"]["w"]))
        ok(ra["side"]["w"] == 322 and ra["sideDisplay"] == "flex" and ra["side"]["x"] == 1587,
           "D5 改后右侧面板仍 322px（贴右，x=1587）", "side=%s x=%s" % (ra["side"]["w"], ra["side"]["x"]))
        ok(ra["chat"]["w"] + ra["side"]["w"] == ra["app"]["w"] - 2 or abs(ra["chat"]["w"] + ra["side"]["w"] - (ra["app"]["w"] - 2)) <= 1,
           "D6 聊天列 + 右面板 = .app 内宽（1576+322=1898=1900-2 边框）",
           "%s+%s vs %s" % (ra["chat"]["w"], ra["side"]["w"], ra["app"]["w"] - 2))
        ok(not ra["overflowX"] and ra["docScrollW"] == 1920, "D7 1920 改后无横向溢出", "scrollW=%s" % ra["docScrollW"])
        ok(not rb["overflowX"], "D8 1920 改前也无横向溢出")
        ok(ra["jsErrors"] == 0 and len(ea) == 0 and ra["externalReqs"] == 0 and ra["unknownApi"] == [],
           "D9 改后：0 JS 报错 / 0 外部请求 / 0 未知接口")
        ok(rb["bubbleWMax"] == 796 and ra["bubbleWMax"] == 1516,
           "D10 长消息气泡最大宽度：改前 796px → 改后 1516px（14px 字号约 50→95 汉字/行，自然伸展）",
           "before=%s after=%s" % (rb["bubbleWMax"], ra["bubbleWMax"]))
        ok(ra["msgCount"] == rb["msgCount"] == 11, "D11 消息渲染数量一致（10 消息 + 1 确认卡）", str(ra["msgCount"]))

        # ---- 「我的」日历 ----
        def mine(html):
            state = m.build_state()
            ctx, page, errs = m.open_page(b, state, html, {"width": 1920, "height": 1032})
            page.click("#tabBtnMine")
            page.wait_for_timeout(500)
            r = page.evaluate(m.MEASURE_JS)
            ctx.close()
            return r
        mb, ma = mine(m.ORIG), mine(m.PATCHED)
        ok(mb["side"]["w"] == 760 and ma["side"]["w"] == 760 and ma["sideMaxW"] == "68%",
           "M1 「我的」日历右面板：改前 760px → 改后 760px（max-width:68% 未动）", "before=%s after=%s" % (mb["side"]["w"], ma["side"]["w"]))
        ok(ma["chat"]["w"] == 1138 and mb["chat"]["w"] == 418,
           "M2 「我的」tab 下左聊天列随宽屏扩展：418 → 1138px", "before=%s after=%s" % (mb["chat"]["w"], ma["chat"]["w"]))
        ok(not ma["overflowX"], "M3 「我的」tab 1920 无横向溢出")

        # ---- 390×844 手机端 ----
        rmb, smb, emb, _ = run(b, m.ORIG, {"width": 390, "height": 844}, snap=True)
        rma, sma, ema, _ = run(b, m.PATCHED, {"width": 390, "height": 844}, snap=True)
        diffs = [(x, y) for x, y in zip(smb, sma) if x != y]
        ok(len(smb) == len(sma) == 833 and len(diffs) == 0,
           "P1 390×844 手机端：833 个元素逐元素 rect/样式 0 差异（<900px 零改动）",
           "elements=%d/%d diffs=%d" % (len(smb), len(sma), len(diffs)))
        ok(rmb["app"]["w"] == rma["app"]["w"] == 390 and rmb["chat"]["w"] == rma["chat"]["w"] == 388
           and rmb["sideDisplay"] == rma["sideDisplay"] == "none" and rmb["composer"]["w"] == rma["composer"]["w"] == 388,
           "P2 390 下 .app=390 / 聊天列=388 / 右面板隐藏 / 输入区=388 改前改后一致",
           "app=%s chat=%s side=%s composer=%s" % (rma["app"]["w"], rma["chat"]["w"], rma["sideDisplay"], rma["composer"]["w"]))
        ok(not rma["overflowX"] and rmb["overflowX"] == rma["overflowX"], "P3 390 无横向溢出且改前改后一致")
        ok(rma["jsErrors"] == 0 and len(ema) == 0 and rma["externalReqs"] == 0,
           "P4 390 改后 0 JS 报错 / 0 外部请求")

        # ---- 断点矩阵 ----
        cases = [
            (1440, 900, 1420, 10, 322),
            (1120, 900, 1100, 10, 322),
        ]
        for vw, vh, exp_app, exp_x, exp_side in cases:
            r1, _, _, _ = run(b, m.PATCHED, {"width": vw, "height": vh})
            ok(r1["app"]["w"] == exp_app and r1["app"]["x"] == exp_x and r1["side"]["w"] == exp_side and not r1["overflowX"],
               "B%d %d×%d 改后：.app=%d / 左右边距 %d / 右面板 %d / 无横向溢出" % (vw, vw, vh, exp_app, exp_x, exp_side),
               "app=%s x=%s side=%s" % (r1["app"]["w"], r1["app"]["x"], r1["side"]["w"]))
        for vw, vh in [(1119, 900), (900, 900), (768, 1024)]:
            r1, _, _, _ = run(b, m.ORIG, {"width": vw, "height": vh})
            r2, _, _, _ = run(b, m.PATCHED, {"width": vw, "height": vh})
            same = (r1["app"]["w"] == r2["app"]["w"] and r1["chat"]["w"] == r2["chat"]["w"]
                    and r1["side"]["w"] == r2["side"]["w"] and r1["sideDisplay"] == r2["sideDisplay"]
                    and r1["appMarginLpx"] == r2["appMarginLpx"])
            ok(same, "B%d %d×%d 改前=改后（%d~1119 断点外不动）" % (vw, vw, vh, 1120),
               "app=%s→%s" % (r1["app"]["w"], r2["app"]["w"]))
        b.close()

    out = m.EVID / "ui_layout_assert.log"
    out.write_text("\n".join(LOG) + "\n\nSUMMARY pass=%d fail=%d\n" % (PASS, FAIL), "utf-8")
    print("\nSUMMARY pass=%d fail=%d" % (PASS, FAIL))
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
