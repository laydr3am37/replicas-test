#!/usr/bin/env python3
"""把 data.json 内嵌进 index.html 的兜底数据块。

用法（在任意目录执行）：
    python3 dashboard/build.py

作用：读 dashboard/data.json，压缩成一行 JSON，替换 index.html 里
<script id="fallback-data" type="application/json">…</script> 的内容。
这样双击本地 index.html（file://）时即使 fetch 被 CORS 拦住，也能直接用内嵌数据渲染。
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT / "data.json"
HTML = ROOT / "index.html"
PATTERN = re.compile(
    r'(<script id="fallback-data" type="application/json">)(.*?)(</script>)', re.S
)

def main() -> int:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if "</script" in payload.lower():
        raise SystemExit("data.json 里出现 </script，会截断内嵌脚本块，请转义后再生成")
    html = HTML.read_text(encoding="utf-8")
    if not PATTERN.search(html):
        raise SystemExit("index.html 里找不到 fallback-data 脚本块")
    html = PATTERN.sub(lambda m: m.group(1) + payload + m.group(3), html, count=1)
    HTML.write_text(html, encoding="utf-8")

    items = data.get("items", [])
    prices = data.get("prices", [])
    points = sum(len(s.get("points", [])) for p in prices for s in p.get("series", []))
    print(f"内嵌完成：{len(items)} 条条目 / {len(prices)} 款价格 / {points} 个价格点 / "
          f"{len(data.get('tasks', []))} 个任务 → {HTML}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
