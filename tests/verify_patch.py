#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2026-12-27 大厅宽屏自适应预览补丁 · 静态校验（不联网、不登录）。

检查项：
  1. 线上基准 orig.html 字节数 / sha256；
  2. index.html 与 orig.html 只差 1 行（@media (min-width:1120px) 那条），逐字节其余一致；
  3. room_wide.patch 能干净 apply 到 orig.html 副本（git apply --check / patch）；
  4. 右侧面板 322px、「我的」日历 760px/68%、<900px 媒体查询等规则原样保留；
  5. demo.html 是静态快照：无 <script>、无外链 http(s)；
  6. 脱敏扫描：页面/补丁/demo 无 PIN 哈希、密钥、手机号、邮箱等敏感信息。
"""
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORIG = ROOT / "orig.html"
NEW = ROOT / "index.html"
PATCH = ROOT / "room_wide.patch"
DEMO = ROOT / "demo.html"

ORIG_BYTES = 242033
ORIG_SHA = "5f3642533de133f45a316ffb9d7be40e1904364f6a66569b7d17d5e8455d3e7a"
OLD_RULE = "@media (min-width:1120px){ .app{max-width:1180px} }"
NEW_RULE = "@media (min-width:1120px){ .app{max-width:none;width:calc(100% - 20px)} } /* 宽屏自适应：去 1180px 上限，左右各留 10px */"

PASS = 0
FAIL = 0
LINES = []


def ok(cond, name, extra=""):
    global PASS, FAIL
    line = ("ok   " if cond else "FAIL ") + name + ("  [" + extra + "]" if extra else "")
    LINES.append(line)
    print(line)
    if cond:
        PASS += 1
    else:
        FAIL += 1


def sha(b):
    return hashlib.sha256(b).hexdigest()


def main():
    ob = ORIG.read_bytes()
    nb = NEW.read_bytes()
    ok(len(ob) == ORIG_BYTES, "1.1 线上基准 orig.html 字节数 = 242,033", str(len(ob)))
    ok(sha(ob) == ORIG_SHA, "1.2 orig.html sha256 = 5f364253…3e7a", sha(ob)[:16])
    ot, nt = ob.decode("utf-8"), nb.decode("utf-8")
    ok(ot.count(OLD_RULE) == 1, "2.1 基准页恰好 1 处原规则 max-width:1180px")
    ok(nt.count(NEW_RULE) == 1 and nt.count(OLD_RULE) == 0, "2.2 预览页恰好 1 处新规则（原规则已替换）")
    ok(nt.replace(NEW_RULE, OLD_RULE) == ot, "2.3 预览页把新规则换回旧规则后与基准页逐字节一致（只改 1 行）")
    ok(nt.count("\n") == ot.count("\n"), "2.4 行数不变", str(nt.count("\n")))
    ok(len(nb) - len(ob) == 84, "2.5 字节增量 +84 B", str(len(nb) - len(ob)))

    # 补丁文件
    pt = PATCH.read_text("utf-8")
    plines = pt.splitlines()
    dels = [l for l in plines if l.startswith("-") and not l.startswith("---")]
    adds = [l for l in plines if l.startswith("+") and not l.startswith("+++")]
    ok(pt.count("@@ ") == 1 and len(dels) == 1 and len(adds) == 1, "3.1 patch = 1 hunk / 1 删 1 增",
       "hunk=%d del=%d add=%d" % (pt.count("@@ "), len(dels), len(adds)))
    ok(("-" + OLD_RULE) in pt and ("+" + NEW_RULE) in pt, "3.2 patch 内容 = 旧规则 → 新规则")
    with tempfile.TemporaryDirectory() as td:
        shutil.copy(ORIG, Path(td) / "room_index.html")
        r = subprocess.run(["git", "apply", "--check", str(PATCH)], cwd=td, capture_output=True, text=True)
        ok(r.returncode == 0, "3.3 git apply --check 对基准副本通过", r.stderr.strip()[:120])
        r2 = subprocess.run(["git", "apply", str(PATCH)], cwd=td, capture_output=True, text=True)
        applied = (Path(td) / "room_index.html").read_bytes() if r2.returncode == 0 else b""
        ok(r2.returncode == 0 and applied == nb, "3.4 打补丁后的文件与 index.html 逐字节一致", sha(applied)[:16])
        if shutil.which("patch"):
            shutil.copy(ORIG, Path(td) / "room_index.html")
            r3 = subprocess.run(["patch", "-p1", "--dry-run", "-i", str(PATCH)], cwd=td, capture_output=True, text=True, input="")
            ok(r3.returncode == 0, "3.5 GNU patch --dry-run 通过", (r3.stdout or r3.stderr).strip()[:80])
        else:
            ok(r.returncode == 0, "3.5 本机无 GNU patch 二进制，以 git apply --check 通过为准")

    # 关键规则保留（改前改后出现次数一致）
    keys = [
        ".side{display:flex;flex:0 0 322px;width:322px}",
        ".app[data-side-tab=\"mine\"] .side{flex:0 0 760px;width:760px;max-width:68%}",
        "@media (min-width:900px){\n  .app{height:calc(100dvh - 66px);margin:10px auto 16px;border-radius:16px}\n}",
        "@media (min-width:900px){.app{height:calc(100dvh - 20px);margin:10px auto}}",
        "@container chat (min-width:900px){",
        "@container chat (max-width:899px){",
        "@container chat (max-width:1049px){",
        "@container chat (max-width:480px){",
        "@media (max-width:899px){",
        "@media (max-width:600px){",
        "@media (max-width:480px){",
    ]
    for i, k in enumerate(keys, 1):
        ok(ot.count(k) == nt.count(k) and ot.count(k) >= 1, "4.%d 关键规则原样保留 ×%d: %s" % (i, ot.count(k), k.replace("\n", " ")[:64]))
    # <900px 零改动：把唯一改动行剔除后两文件相同已由 2.3 证明；再确认改动行在 min-width:1120 媒体查询内
    ok("min-width:1120px" in NEW_RULE and "max-width" not in NEW_RULE.split("width:calc")[0].split("max-width:none")[1],
       "4.12 改动仅在 @media (min-width:1120px) 内（<900px 无任何 CSS 改动）")

    # demo.html 静态快照
    dt = DEMO.read_text("utf-8")
    ok("<script" not in dt.lower(), "5.1 demo.html 无 <script>（纯静态快照，零请求）")
    ok(not re.search(r"https?://", dt), "5.2 demo.html 无外链 http(s)")
    ok(NEW_RULE in dt, "5.3 demo.html 含新宽屏规则（宽屏自适应随窗口生效）")
    ok("#app" in dt or 'id="app"' in dt, "5.4 demo.html 含已渲染的 #app 界面")

    # 脱敏扫描（文本类交付物）
    scan_files = [NEW, DEMO, PATCH, ROOT / "README.md"] if (ROOT / "README.md").exists() else [NEW, DEMO, PATCH]
    pats = [r"PIN_HASH", r"AI_ROOM_PIN", r"Bearer\s+[A-Za-z0-9._-]{12,}", r"sk-[A-Za-z0-9]{16,}",
            r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", r"91045483", r"\+852", r"lcjpxt",
            r"mock-secret", r"secret\s*[:=]\s*['\"][^'\"]{8,}"]
    hits = []
    for f in scan_files:
        t = f.read_text("utf-8")
        for p in pats:
            for m in re.finditer(p, t):
                hits.append((f.name, p, m.group(0)[:40]))
    ok(len(hits) == 0, "6.1 脱敏扫描（PIN/Token/邮箱/手机号/密钥）0 命中", "; ".join(map(str, hits[:3])))
    # 页面原本就是公网匿名可取，确认无内嵌密钥字样
    for word in ["PIN_HASHES", "CUE_WEBHOOK_URL", "CUE2_WEBHOOK_URL", "write_token", "Authorization: Bearer "]:
        ok(word not in nt, "6.2 预览页不含敏感字样: " + word)

    print("\nSUMMARY pass=%d fail=%d" % (PASS, FAIL))
    out = ROOT / "tests" / "logs"
    out.mkdir(parents=True, exist_ok=True)
    (out / "verify_patch.log").write_text("\n".join(LINES) + "\n\nSUMMARY pass=%d fail=%d\n" % (PASS, FAIL), "utf-8")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
