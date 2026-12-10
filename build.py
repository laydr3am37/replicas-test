#!/usr/bin/env python3
"""把 data.json、public/macro.json 和 public/assets.json 内嵌进 index.html 的兜底数据块。

用法（在任意目录执行）：
    python3 dashboard/build.py

作用：
  1. 读 data.json，压缩成一行 JSON，替换 index.html 里
     <script id="fallback-data" type="application/json">…</script> 的内容。
  2. 读 public/macro.json（宏观趋势数据），同样压缩后写进
     <script id="fallback-macro" type="application/json">…</script>。
  3. 读 public/assets.json（资产与价格清单），写进
     <script id="fallback-assets" type="application/json">…</script>。
这样双击本地 index.html（file://）时即使 fetch 被 CORS 拦住，也能直接用内嵌数据渲染，
包括「📈 宏观趋势」的六条曲线与成交量柱，以及「💳 资产与价格」整张清单。
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT / "data.json"
MACRO = ROOT / "public" / "macro.json"
ASSETS = ROOT / "public" / "assets.json"
HTML = ROOT / "index.html"


def block_pattern(script_id: str):
    return re.compile(
        r'(<script id="' + script_id + r'" type="application/json">)(.*?)(</script>)', re.S
    )


def embed(html: str, script_id: str, payload: str) -> str:
    pat = block_pattern(script_id)
    if not pat.search(html):
        raise SystemExit(f"index.html 里找不到 {script_id} 脚本块")
    return pat.sub(lambda m: m.group(1) + payload + m.group(3), html, count=1)


def main() -> int:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    html = HTML.read_text(encoding="utf-8")

    macro = None
    macro_payload = ""
    if MACRO.exists():
        macro = json.loads(MACRO.read_text(encoding="utf-8"))
        macro_payload = json.dumps(macro, ensure_ascii=False, separators=(",", ":"))

    assets = None
    assets_payload = ""
    if ASSETS.exists():
        assets = json.loads(ASSETS.read_text(encoding="utf-8"))
        assets_payload = json.dumps(assets, ensure_ascii=False, separators=(",", ":"))

    for name, body in (("fallback-data", payload), ("fallback-macro", macro_payload),
                       ("fallback-assets", assets_payload)):
        if "</script" in body.lower():
            raise SystemExit(f"{name} 里出现 </script，会截断内嵌脚本块，请转义后再生成")
        html = embed(html, name, body)
    HTML.write_text(html, encoding="utf-8")

    items = data.get("items", [])
    prices = data.get("prices", [])
    points = sum(len(s.get("points", [])) for p in prices for s in p.get("series", []))
    print(f"内嵌完成：{len(items)} 条条目 / {len(prices)} 款价格 / {points} 个价格点 / "
          f"{len(data.get('tasks', []))} 个任务 → {HTML}")
    if macro:
        vol_assets = [a["key"] for a in macro.get("assets", []) if a.get("volume_available")]
        print(f"宏观趋势：{len(macro.get('assets', []))} 个标的 / {len(macro.get('days', []))} 天 / "
              f"有成交量 {len(vol_assets)} 个（{', '.join(vol_assets) or '无'}） / "
              f"内嵌 {len(macro_payload) / 1024:.1f} KB")
    else:
        print("!! 没找到 public/macro.json，宏观趋势页会显示无数据（先跑 python3 fetch_macro.py）")
    if assets:
        need = sum(1 for a in assets.get("assets", [])
                   if a.get("status") in ("pending", "reviewing") or a.get("urgency") == "high")
        print(f"资产与价格：{len(assets.get('assets', []))} 项 / 待跟进 {need} 项 / "
              f"内嵌 {len(assets_payload) / 1024:.1f} KB")
    else:
        print("!! 没找到 public/assets.json，资产与价格页会显示无数据（先建这份文件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
