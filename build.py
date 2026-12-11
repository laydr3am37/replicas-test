#!/usr/bin/env python3
"""把 data.json 内嵌进 index.html 的兜底数据块，并生成公开发布用的 public/feed.json。

重要：看板从 2026-12-11 起分公开 / 私人两层。
  公开（进仓库、上 GitHub Pages）：热点、数码神价、价格走势、宏观趋势。
  私人（只进 Cloudflare KV，靠 PIN 解锁）：日历清单、资产与价格、演唱会动态、盯梢任务、备注。
所以本脚本只把「公开部分」写进 index.html 和 public/feed.json；
私人部分由 sync_private.py 推到 Worker（deploy.sh 已串好），绝不进仓库。

用法（在任意目录执行）：
    python3 build.py
"""
import datetime
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT / "data.json"
MACRO = ROOT / "public" / "macro.json"
FEED = ROOT / "public" / "feed.json"
HTML = ROOT / "index.html"

# extraTabs：服务端下发的私有页签（「设备与额度」等），同样只能进 KV，绝不内嵌进公开页面
PRIVATE_KEYS = ("tasks", "concerts", "calendar_promo", "extraTabs")


def block_pattern(script_id: str):
    return re.compile(
        r'(<script id="' + script_id + r'" type="application/json">)(.*?)(</script>)', re.S
    )


def embed(html: str, script_id: str, payload: str) -> str:
    pat = block_pattern(script_id)
    if not pat.search(html):
        raise SystemExit(f"index.html 里找不到 {script_id} 脚本块")
    return pat.sub(lambda m: m.group(1) + payload + m.group(3), html, count=1)


def latest_item_time(data: dict):
    """最新一条条目的时间（页面顶部「数据同步」用它，比 meta 里的旧时间靠谱）。"""
    best = None
    for it in data.get("items") or []:
        raw = str(it.get("date") or "").strip()
        if not raw:
            continue
        if len(raw) == 10:
            raw += "T00:00:00+08:00"
        try:
            t = datetime.datetime.fromisoformat(raw)
        except ValueError:
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=8)))
        if best is None or t > best:
            best = t
    return best


def public_projection(data: dict) -> dict:
    """公开部分：去掉任务、演唱会（含演唱会条目）与档期。"""
    out = {k: v for k, v in data.items() if k not in PRIVATE_KEYS and k != "items"}
    out["items"] = [i for i in (data.get("items") or []) if i.get("cat") != "concert"]
    latest = latest_item_time(data)
    if latest is not None:
        stamp_txt = latest.astimezone(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
        out["generated_at"] = stamp_txt
        if isinstance(out.get("meta"), dict):
            out["meta"]["generated_at"] = stamp_txt
    return out


def main() -> int:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    pub = public_projection(data)
    payload = json.dumps(pub, ensure_ascii=False, separators=(",", ":"))

    html = HTML.read_text(encoding="utf-8")

    macro = None
    macro_payload = ""
    if MACRO.exists():
        macro = json.loads(MACRO.read_text(encoding="utf-8"))
        macro_payload = json.dumps(macro, ensure_ascii=False, separators=(",", ":"))

    # 资产不再内嵌：它属于私人数据，只在解锁后从 Worker 拉。
    for name, body in (("fallback-data", payload), ("fallback-macro", macro_payload),
                       ("fallback-assets", "")):
        if "</script" in body.lower():
            raise SystemExit(f"{name} 里出现 </script，会截断内嵌脚本块，请转义后再生成")
        html = embed(html, name, body)
    HTML.write_text(html, encoding="utf-8")

    # 公开发布数据（页面优先读它，读不到才用内嵌兜底）
    FEED.write_text(payload, encoding="utf-8")

    items = data.get("items", [])
    prices = data.get("prices", [])
    points = sum(len(s.get("points", [])) for p in prices for s in p.get("series", []))
    print(f"公开内嵌：{len(pub['items'])} 条（热点 + 数码）/ {len(prices)} 款价格 / {points} 个价格点 → index.html")
    print(f"公开数据文件：public/feed.json（{len(payload)/1024:.1f} KB）")
    priv_items = len(items) - len(pub["items"])
    print(f"私人数据留在本地，由 sync_private.py 同步：演唱会条目 {priv_items} 条 / "
          f"任务 {len(data.get('tasks', []))} 个 / 资产见 public/assets.json")
    if macro:
        vol_assets = [a["key"] for a in macro.get("assets", []) if a.get("volume_available")]
        print(f"宏观趋势：{len(macro.get('assets', []))} 个标的 / {len(macro.get('days', []))} 天 / "
              f"有成交量 {len(vol_assets)} 个（{', '.join(vol_assets) or '无'}） / "
              f"内嵌 {len(macro_payload) / 1024:.1f} KB")
    else:
        print("!! 没找到 public/macro.json，宏观趋势页会显示无数据（先跑 python3 fetch_macro.py）")
    if not (ROOT / "public" / "assets.json").exists():
        print("!! 没找到 public/assets.json，解锁后的资产页会空（本地源文件丢了）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
