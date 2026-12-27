#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 index.html（线上现版 + 单行补丁）用本地 mock 渲染后导出静态快照 demo.html。

- 仅用于公开预览链接（htmlpreview）：去掉全部 <script>，无外链、无请求、无真实数据；
- 保留补丁后的内联 CSS —— 打开后拖动窗口即可看到 1120px 以上铺满 / 以下原样；
- 示例消息全部为「【mock 示例】」合成文案。

运行：
  LD_LIBRARY_PATH=/workspace/.libs/root/usr/lib/x86_64-linux-gnu:/workspace/.libs/root/lib/x86_64-linux-gnu \
    python3 room-wide-preview/tests/build_demo.py
"""
import hashlib
import re
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_and_shoot as m  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "demo.html"


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        st = m.build_state()
        ctx, page, errs = m.open_page(b, st, m.PATCHED, {"width": 1920, "height": 1032})
        html = page.content()
        ctx.close()
        b.close()
    no_scripts = re.sub(r"<script\b[^>]*>.*?</script>\s*", "", html, flags=re.S | re.I)
    assert "<script" not in no_scripts.lower()
    no_scripts = re.sub(r"<title>.*?</title>",
                        "<title>宽屏自适应预览（静态 mock 快照） · ai-room 讨论组</title>",
                        no_scripts, count=1, flags=re.S)
    assert not re.search(r"https?://", no_scripts), "demo.html 不应含外链"
    OUT.write_text(no_scripts, "utf-8")
    print("demo.html bytes=%d sha256=%s scripts_removed=%s jsErrors=%d" %
          (len(no_scripts.encode()), hashlib.sha256(no_scripts.encode()).hexdigest(), True, len(errs)))


if __name__ == "__main__":
    main()
