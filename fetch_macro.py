#!/usr/bin/env python3
"""抓取 6 类交易标的近 1 年日线收盘价，生成 public/macro.json（看板「📈 宏观趋势」用）。

数据源：Yahoo Finance Chart API v8，无需 API Key：
    https://query2.finance.yahoo.com/v8/finance/chart/<symbol>?range=1y&interval=1d
同一出口 IP 连续请求会被限流（429 / 连接被掐），所以这里逐个请求、间隔 2.5 秒、失败退避重试，
并在 query1 / query2 两个入口之间轮换。

时间轴：统一到「亚洲/上海」自然日，近 365 天每天一条。
某标的当天没有成交（周末、假期、该品种当天不交易）时，用前一有效收盘价前向填充；
每个标的带一条 closed 串（'1' = 当天无成交、值为前值填充，'0' = 当天真实收盘），前端据此在
Tooltip 里提示「休市 · 沿用前值」，六个品种因此能在同一条横轴上平滑叠加。

用法：
    python3 fetch_macro.py            # 抓取并写 public/macro.json
    python3 fetch_macro.py --check    # 只抓取、打印校验信息，不落盘
    python3 build.py && ./deploy.sh   # 内嵌兜底数据 + 部署
"""
from __future__ import annotations

import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent
OUT = ROOT / "public" / "macro.json"
TZ = ZoneInfo("Asia/Shanghai")
DAYS = 365

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HOSTS = ("https://query2.finance.yahoo.com", "https://query1.finance.yahoo.com")

# key, 显示名, emoji, Yahoo 代码, 单位, 小数位, 口径说明, 成交量单位, 成交量说明
ASSETS = [
    ("dxy", "美元指数", "💵", "DX-Y.NYB", "点", 2,
     "ICE 美元指数（DXY）：美元对欧元/日元/英镑等一篮子货币的强弱，涨＝美元走强。",
     None, "美元指数是 OTC 指数，公开免费数据源不提供成交量。"),
    ("oil", "WTI 原油", "🛢️", "CL=F", "美元/桶", 2,
     "NYMEX WTI 原油近月期货收盘价，涨＝油价走高。",
     "手（合约）", "NYMEX 近月合约成交量（手）。"),
    ("btc", "比特币", "₿", "BTC-USD", "美元", 0,
     "BTC/USD 现货收盘价（24/7 交易，没有休市日）。",
     "美元（名义额）", "BTC-USD 成交量按 Yahoo 口径折算成美元名义额。"),
    ("us", "标普 500", "🇺🇸", "^GSPC", "点", 1,
     "S&P 500 指数收盘点位，美股大盘基准。",
     "股（Yahoo 口径）", "成份股合并成交量，Yahoo 按股计。"),
    ("cn", "上证指数", "🇨🇳", "000001.SS", "点", 1,
     "上证综指收盘点位，A 股大盘基准。",
     "手（Yahoo 口径）", "沪市成交量，Yahoo 贸易单位与交易所公告略有出入，看放量倍数即可。"),
    ("fx", "美元兑人民币", "💱", "CNY=X", "CNY / 1 USD", 4,
     "USD/CNY 汇率：数字上行＝1 美元能换更多人民币＝人民币贬值、美元走强（方向与 DXY 同向）。",
     None, "汇率是 OTC 市场，公开免费数据源不提供成交量。"),
]


def fetch_json(url: str, tries: int = 5) -> dict:
    """带退避重试的 JSON 抓取，HTTP 429 / 连接中断都会换入口再试。"""
    last = None
    for i in range(tries):
        host = HOSTS[i % len(HOSTS)]
        target = host + url
        try:
            req = urllib.request.Request(target, headers={
                "User-Agent": UA,
                "Accept": "application/json,text/plain,*/*",
                "Accept-Language": "en-US,en;q=0.9",
            })
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:                                    # noqa: BLE001
            last = e
            delay = (2, 4, 8, 15, 20)[min(i, 4)]
            print(f"      · 第 {i + 1} 次失败（{e}），{delay}s 后重试", file=sys.stderr)
            time.sleep(delay)
    raise RuntimeError(f"抓取失败：{url} → {last}")


def yahoo_series(symbol: str):
    """返回 ([(date, close, volume), ...], meta)，按标的所在交易所时区换算成当地自然日。

    volume 原样保留：Yahoo 对 OTC/指数可能返回 0 或 null，这里统一记 None（不伪造）。
    """
    q = urllib.parse.quote(symbol, safe="")
    data = fetch_json(f"/v8/finance/chart/{q}?range=1y&interval=1d&includePrePost=false")
    res = (data.get("chart") or {}).get("result") or []
    if not res:
        err = (data.get("chart") or {}).get("error")
        raise RuntimeError(f"{symbol} 返回空结果：{err}")
    r0 = res[0]
    meta = r0.get("meta") or {}
    tz = ZoneInfo(meta.get("exchangeTimezoneName") or "UTC") if meta.get("exchangeTimezoneName") else ZoneInfo("UTC")
    ts = r0.get("timestamp") or []
    quote = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
    closes = quote.get("close") or []
    vols = quote.get("volume") or []
    out = []
    for i, t in enumerate(ts):
        c = closes[i] if i < len(closes) else None
        if c is None:
            continue
        v = vols[i] if i < len(vols) else None
        v = float(v) if v not in (None, 0) else None      # 0 = 该源没有成交量，记 None
        d = datetime.fromtimestamp(t, tz).date()
        out.append((d, float(c), v))
    # 同一天多根（极少见）取最后一根
    dedup = {}
    for d, c, v in out:
        dedup[d] = (c, v)
    pts = sorted((d, cv[0], cv[1]) for d, cv in dedup.items())
    if len(pts) < 60:
        raise RuntimeError(f"{symbol} 有效日线只有 {len(pts)} 根，数据不完整")
    return pts, meta


def coingecko_btc():
    """BTC 的备用源（Yahoo 挂了时用），CoinGecko 免费接口无需 Key；总成交量按美元计。"""
    req = urllib.request.Request(
        "https://api.coingecko.com/api/v3/coins/bitcoin/market_chart?vs_currency=usd&days=365&interval=daily",
        headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=45) as r:
        data = json.loads(r.read().decode("utf-8"))
    vols = {}
    for t, v in data.get("total_volumes") or []:
        vols[datetime.fromtimestamp(t / 1000, ZoneInfo("UTC")).date()] = float(v)
    pts = []
    for t, v in data.get("prices") or []:
        d = datetime.fromtimestamp(t / 1000, ZoneInfo("UTC")).date()
        pts.append((d, float(v), vols.get(d)))
    return sorted(dict((d, (c, v)) for d, c, v in pts).items())


def flag_volume_outliers(real):
    """找出与自身口径明显不一致的成交量（例如数据源最后一天换了单位）。

    只做标记、不改历史：偏离近 60 个有效量中位数 30 倍以上的点视为口径异常，
    返回 {date: raw_value}，前端把它们显示为「口径异常」而不是伪造一个倍数。
    """
    import statistics
    vols = [(d, v) for d, _, v in real if v]
    if len(vols) < 60:
        return {}
    med = statistics.median(v for _, v in vols)
    bad = {}
    for d, v in vols:
        if v > med * 30 or v < med / 30:
            bad[d] = round(v, 2)
    return bad


def main() -> int:
    check_only = "--check" in sys.argv
    now = datetime.now(TZ)
    end = now.date()
    start = end - timedelta(days=DAYS - 1)
    days = [start + timedelta(d) for d in range(DAYS)]

    assets, problems = [], {}
    for key, name, emoji, symbol, unit, dec, note, vol_unit, vol_note in ASSETS:
        print(f"== 抓取 {name}（{symbol}）…", file=sys.stderr)
        try:
            pts, meta = yahoo_series(symbol)
        except Exception as e:                                     # noqa: BLE001
            print(f"   ! {symbol} 主源失败：{e}", file=sys.stderr)
            if key == "btc":
                pts = coingecko_btc()
                meta = {"symbol": "BTC-USD", "fullExchangeName": "CoinGecko"}
            else:
                problems[key] = str(e)
                continue
        price_map = {d: (c, v) for d, c, v in pts if start <= d <= end}
        if not price_map:
            problems[key] = "近 1 年没有可用收盘价"
            continue
        vals, vols, closed, ptr = [], [], [], None
        for d in days:
            vv = None
            if d in price_map:
                ptr, vv = price_map[d]           # 只有真实成交日才有成交量
                closed.append("0")
            else:
                closed.append("1")               # 休市：价格用前值，成交量留空
            vals.append(None if ptr is None else round(ptr, dec))
            vols.append(None if vv is None else round(float(vv), 0))
        real = [(d, c, v) for d, c, v in pts if d in price_map]
        bad = flag_volume_outliers(real)
        for i, d in enumerate(days):
            if d in bad:
                vols[i] = None            # 口径异常的点不画柱，原始值放在 volume_outliers
        last_d, last_v, _ = real[-1]
        prev_d, prev_v = (real[-2][0], real[-2][1]) if len(real) > 1 else (None, None)
        has_vol = any(v is not None for v in vols)
        assets.append({
            "key": key, "name": name, "emoji": emoji, "symbol": symbol,
            "exchange": (meta or {}).get("fullExchangeName") or "",
            "unit": unit, "decimals": dec, "note": note,
            "values": vals,
            "closed": "".join(closed),
            "volumes": vols,
            "volume_unit": vol_unit if has_vol else None,
            "volume_note": vol_note,
            "volume_available": has_vol,
            "volume_outliers": {str(i): v for i, v in ((days.index(d), val) for d, val in bad.items())},
            "raw_points": len(real),
            "last": {"date": last_d.isoformat(), "price": round(last_v, dec)},
            "prev": ({"date": prev_d.isoformat(), "price": round(prev_v, dec)}
                     if prev_d else None),
        })
        vtxt = f"成交量 {sum(1 for v in vols if v is not None)} 天" if has_vol else "无公开成交量"
        print(f"   ✓ {len(real)} 个真实收盘，最新 {last_d} = {round(last_v, dec)}；{vtxt}"
              + (f"；口径异常 {len(bad)} 天" if bad else ""), file=sys.stderr)
        time.sleep(2.5)   # 防限流：逐个来

    if problems:
        print("\n!! 有标的数据没抓到：" + json.dumps(problems, ensure_ascii=False), file=sys.stderr)
        return 2
    if len(assets) != len(ASSETS):
        print("!! 标的数量不足，放弃写文件", file=sys.stderr)
        return 2

    payload = {
        "meta": {
            "title": "宏观横向趋势",
            "generated_at": now.isoformat(timespec="seconds"),
            "source": "Yahoo Finance Chart API v8（日线收盘，近 1 年，免 API Key）",
            "axis_note": f"统一横轴：{start} → {end} 共 {DAYS} 个自然日（亚洲/上海日期）；"
                         "休市日沿用前一有效收盘价，closed=1 标记为前值填充；"
                         "成交量只保留数据源给出的真实值，外汇与美元指数为 null",
            "disclaimer": "价格为公开日线收盘价，仅供走势对比，不构成投资建议。",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "days": DAYS,
        },
        "days": [d.isoformat() for d in days],
        "assets": assets,
    }

    covered = {a["last"]["date"] for a in assets}
    print(f"\n覆盖 {len(assets)} 个标的 / {DAYS} 天 / 最新收盘日 {', '.join(sorted(covered))}")
    if check_only:
        print("（--check：不写文件）")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"已写入 {OUT}（{OUT.stat().st_size / 1024:.1f} KB）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
