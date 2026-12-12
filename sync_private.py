#!/usr/bin/env python3
"""把本地私人数据（资产 / 演唱会 / 盯梢任务 / 日历档期 / 演唱会条目）推进 Cloudflare KV。

私人数据不再进仓库、也不进 GitHub Pages：
  - 本地 `data.json`、`public/assets.json`、`public/concerts.json` 仍是唯一源（定时任务照旧改它们）
  - 发布时 build.py 只把「公开部分」写进 index.html / public/feed.json
  - 私人部分由本脚本 PUT 到 Worker 的 `/private`（KV 键 private_v1），只有带 PIN 会话才能读

口令：`work/mr7-dashboard/.notes-service.key`（600，gitignore，不进仓库）。
缺这个文件就说明还没初始化，脚本会报错退出但不影响站点发布。

用法：python3 sync_private.py [--dry]
"""
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
API = "https://mr7-notes-api.laydr3am37.workers.dev"  # 本机脚本直连 Worker，不走 api.l37.loc.cc 转发（那层是给浏览器用的）
KEY_FILE = ROOT / ".notes-service.key"

# 「设备与额度」这类私有页签只认 6 个字段，多一字段一律剔除；值只留纯文本（去控制字符与尖括号）。
# 与本目录 ../mr7-notes-worker/worker-v2.js 里的白名单保持一致，两边都清洗。
TAB_FIELDS = ("name", "purpose", "status", "expiry_or_reset", "quota_summary", "updated_at")
MAX_TABS = 6
MAX_TAB_ITEMS = 120
MAX_FIELD = 200
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def plain(v, limit=MAX_FIELD):
    s = "" if v is None else str(v)
    s = _CTRL.sub(" ", s).replace("<", "").replace(">", "")
    return " ".join(s.split())[:limit]


def clean_extra_tabs(raw):
    if not isinstance(raw, list):
        return []
    out = []
    for i, tab in enumerate(raw[:MAX_TABS]):
        if not isinstance(tab, dict):
            continue
        label = plain(tab.get("label"), 40)
        if not label:
            continue
        tid = re.sub(r"[^A-Za-z0-9_-]", "", plain(tab.get("id"), 32)) or "t%d" % i
        raw_items = tab.get("items")
        if not isinstance(raw_items, list):
            raw_items = []
        items = []
        for it in raw_items[:MAX_TAB_ITEMS]:
            if not isinstance(it, dict):
                continue
            items.append({k: plain(it.get(k)) for k in TAB_FIELDS})
        out.append({"id": tid, "label": label, "items": items})
    return out


def build_blob():
    data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    assets = json.loads((ROOT / "public" / "assets.json").read_text(encoding="utf-8"))
    try:
        export = json.loads((ROOT / "public" / "concerts.json").read_text(encoding="utf-8"))
    except Exception:
        export = None
    return {
        "generated_at": data.get("generated_at"),
        "assets": assets,
        "concerts": data.get("concerts") or [],
        "tasks": data.get("tasks") or [],
        "calendar_promo": data.get("calendar_promo") or [],
        "concertItems": [i for i in (data.get("items") or []) if i.get("cat") == "concert"],
        "concerts_export": export,
        "extraTabs": clean_extra_tabs(data.get("extraTabs")),
    }


def main():
    blob = build_blob()
    body = json.dumps({"data": blob}, ensure_ascii=False).encode()
    summary = (f"资产 {len(blob['assets'].get('assets', []))} 项 / 演唱会 {len(blob['concerts'])} 组 / "
               f"任务 {len(blob['tasks'])} 个 / 演唱会条目 {len(blob['concertItems'])} 条 / "
               f"私有页签 " + "、".join(f"{t['label']} {len(t['items'])} 条" for t in blob["extraTabs"]) +
               f" / {len(body)/1024:.1f} KB")
    if "--dry" in sys.argv:
        print("dry-run：", summary)
        return 0
    if not KEY_FILE.exists():
        print("!! 缺少 .notes-service.key，私人数据没同步（站点公开部分不受影响）")
        return 0
    key = KEY_FILE.read_text(encoding="utf-8").strip()
    if not key:
        print("!! .notes-service.key 是空的，跳过私人数据同步")
        return 0
    req = urllib.request.Request(
        API + "/private", data=body, method="PUT",
        headers={"Content-Type": "application/json", "X-Service-Key": key,
                 "User-Agent": "mr7-dashboard-sync/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            out = json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        print(f"!! 私人数据同步失败：HTTP {e.code} {e.read().decode()[:160]}")
        return 1
    except Exception as e:
        print(f"!! 私人数据同步失败：{e}")
        return 1
    if not out.get("ok"):
        print("!! 私人数据同步被拒：", json.dumps(out, ensure_ascii=False)[:200])
        return 1
    print("私人数据已同步到 KV：", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
