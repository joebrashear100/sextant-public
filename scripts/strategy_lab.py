#!/usr/bin/env python3
"""strategy_lab.py — experimental rule-based strategy lab on the Alpaca PAPER account.

Purpose: learn something every trading day. This is deliberately OUTSIDE the
event-driven 12-point framework (which trades ~1-3x/month). These are
high-frequency, fully backtestable technical probes that:

  1. backtest against Alpaca daily history   -> instant learning from the past
  2. paper-trade forward on a daily schedule  -> daily learning going forward
  3. self-grade in a ledger                   -> accumulate a real track record

Design constraints (match the repo):
  * Paper-only. The order endpoint is hard-pinned to paper-api.alpaca.markets;
    any attempt to point elsewhere raises. There is no live-money path here.
  * Pure standard library + httpx (already a dep). No numpy/pandas.
  * Credentials from ALPACA_API_KEY / ALPACA_SECRET_KEY (same as the broker).
  * Self-contained ledger at data/lab/ledger.jsonl — never touches the typed store.

Usage:
  python scripts/strategy_lab.py backtest [--years 2]     # backtest all strategies, print leaderboard
  python scripts/strategy_lab.py live [--place]           # grade/exit open trades, find today's entries; --place submits paper orders
  python scripts/strategy_lab.py report                   # ledger summary + open positions + per-strategy P&L
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

# ---- safety: paper only -----------------------------------------------------
DATA_URL = "https://data.alpaca.markets"
PAPER_TRADE_URL = "https://paper-api.alpaca.markets"
LEDGER = Path(__file__).resolve().parent.parent / "data" / "lab" / "ledger.jsonl"

# ---- universe: liquid + diverse (majors, high-beta, and a few book names) ---
UNIVERSE = [
    "AAPL", "MSFT", "NVDA", "AMD", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "NFLX",
    "SPY", "QQQ", "IWM", "COIN", "PLTR", "SOFI", "MARA", "RIOT", "SMCI", "ARM",
    "MNKD", "VIST", "GEV", "VRT", "UBER", "SHOP", "CRWD", "MU", "DELL", "BABA",
]

PER_POSITION_USD = 1000.0     # notional per probe entry
MAX_OPEN_PER_STRATEGY = 8     # concurrency rail per strategy
_TIMEOUT = 20.0


# ---- credentials ------------------------------------------------------------
def _keys() -> tuple[str, str]:
    k, s = os.environ.get("ALPACA_API_KEY", ""), os.environ.get("ALPACA_SECRET_KEY", "")
    if not k or not s:
        sys.exit("ALPACA_API_KEY / ALPACA_SECRET_KEY not set (source ~/.config/alpaca-mcp/alpaca.env)")
    return k, s


def _headers() -> dict[str, str]:
    k, s = _keys()
    return {"APCA-API-KEY-ID": k, "APCA-API-SECRET-KEY": s}


# ---- data -------------------------------------------------------------------
@dataclass
class Bar:
    t: str
    o: float
    h: float
    low: float
    c: float
    v: float


def fetch_bars(symbols: list[str], years: float) -> dict[str, list[Bar]]:
    """Daily bars for each symbol from the Alpaca IEX feed (free tier)."""
    start = (datetime.now(tz=UTC) - timedelta(days=int(365 * years) + 5)).strftime("%Y-%m-%d")
    out: dict[str, list[Bar]] = {s: [] for s in symbols}
    with httpx.Client(timeout=_TIMEOUT) as client:
        # multi-symbol endpoint, paginated
        page: str | None = None
        while True:
            params: dict[str, Any] = {
                "symbols": ",".join(symbols),
                "timeframe": "1Day",
                "start": start,
                "limit": 10000,
                "feed": "iex",
                "adjustment": "all",
            }
            if page:
                params["page_token"] = page
            r = client.get(f"{DATA_URL}/v2/stocks/bars", headers=_headers(), params=params)
            r.raise_for_status()
            data = r.json()
            for sym, bars in (data.get("bars") or {}).items():
                for b in bars:
                    out[sym].append(Bar(b["t"], b["o"], b["h"], b["l"], b["c"], b["v"]))
            page = data.get("next_page_token")
            if not page:
                break
    return {s: sorted(bs, key=lambda b: b.t) for s, bs in out.items()}


def latest_price(symbol: str) -> float | None:
    with httpx.Client(timeout=_TIMEOUT) as client:
        r = client.get(
            f"{DATA_URL}/v2/stocks/{symbol}/trades/latest",
            headers=_headers(),
            params={"feed": "iex"},
        )
        if r.status_code != 200:
            return None
        return float(r.json()["trade"]["p"])


# ---- indicators (pure python) ----------------------------------------------
def sma(closes: list[float], n: int, i: int) -> float | None:
    if i + 1 < n:
        return None
    return sum(closes[i - n + 1 : i + 1]) / n


def rsi(closes: list[float], n: int, i: int) -> float | None:
    if i < n:
        return None
    gains = losses = 0.0
    for j in range(i - n + 1, i + 1):
        d = closes[j] - closes[j - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    if losses == 0:
        return 100.0
    rs = (gains / n) / (losses / n)
    return 100.0 - 100.0 / (1.0 + rs)


# ---- strategies -------------------------------------------------------------
# Each strategy exposes:
#   entry(closes, highs, lows, opens, i) -> bool   # entry signal on bar i
#   exit(closes, i, entry_i) -> (bool, reason)     # exit rule given held-since entry_i
#   max_hold: int
@dataclass
class Strategy:
    name: str
    thesis: str
    max_hold: int


def rsi2_entry(c: list[float], h, low, o, i: int) -> bool:
    r = rsi(c, 2, i)
    s200 = sma(c, 200, i)
    return r is not None and s200 is not None and r < 10.0 and c[i] > s200


def rsi2_exit(c: list[float], i: int, entry_i: int) -> tuple[bool, str]:
    r = rsi(c, 2, i)
    if r is not None and r > 65.0:
        return True, "rsi_reverted"
    if i - entry_i >= 5:
        return True, "time_stop"
    return False, ""


def breakout_entry(c: list[float], h: list[float], low, o, i: int) -> bool:
    if i < 50:
        return False
    hi20 = max(h[i - 20 : i])  # prior 20-day high (excludes today)
    s50 = sma(c, 50, i)
    return s50 is not None and c[i] > hi20 and c[i] > s50


def breakout_exit(c: list[float], i: int, entry_i: int) -> tuple[bool, str]:
    s20 = sma(c, 20, i)
    if s20 is not None and c[i] < s20:
        return True, "trend_break"
    if i - entry_i >= 15:
        return True, "time_stop"
    return False, ""


def gapdown_entry(c: list[float], h, low, o: list[float], i: int) -> bool:
    if i < 200:
        return False
    s200 = sma(c, 200, i)
    gap = (o[i] - c[i - 1]) / c[i - 1]
    return s200 is not None and gap < -0.03 and c[i] > s200  # gap down >3% in an uptrend


def gapdown_exit(c: list[float], i: int, entry_i: int) -> tuple[bool, str]:
    if i - entry_i >= 3:
        return True, "time_stop"
    r = rsi(c, 2, i)
    if r is not None and r > 60.0:
        return True, "bounce"
    return False, ""


STRATS = {
    "rsi2_meanrev": (Strategy("rsi2_meanrev", "buy RSI(2)<10 above 200SMA, exit on bounce/5d", 5), rsi2_entry, rsi2_exit),
    "breakout_momo": (Strategy("breakout_momo", "buy 20d-high breakout above 50SMA, exit <20SMA/15d", 15), breakout_entry, breakout_exit),
    "gapdown_rev": (Strategy("gapdown_rev", "fade >3% gap-down in uptrend, exit bounce/3d", 3), gapdown_entry, gapdown_exit),
}


# ---- backtest ---------------------------------------------------------------
@dataclass
class Trade:
    entry_i: int
    exit_i: int
    ret: float
    hold: int


def backtest_symbol(bars: list[Bar], entry_fn, exit_fn, max_hold: int) -> list[Trade]:
    c = [b.c for b in bars]
    h = [b.h for b in bars]
    low = [b.low for b in bars]
    o = [b.o for b in bars]
    trades: list[Trade] = []
    i = 0
    n = len(bars)
    while i < n - 1:
        if entry_fn(c, h, low, o, i):
            entry_i = i
            entry_px = c[i]
            j = i + 1
            while j < n:
                done, _reason = exit_fn(c, j, entry_i)
                if done or j - entry_i >= max_hold:
                    break
                j += 1
            j = min(j, n - 1)
            trades.append(Trade(entry_i, j, (c[j] - entry_px) / entry_px, j - entry_i))
            i = j + 1  # no overlapping trades per symbol/strategy
        else:
            i += 1
    return trades


def stats(trades: list[Trade]) -> dict[str, Any]:
    if not trades:
        return {"n": 0}
    rets = [t.ret for t in trades]
    wins = [r for r in rets if r > 0]
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    sd = var ** 0.5
    # equity curve (compounded, sequential per-trade — rough, ignores overlap across symbols)
    eq = 1.0
    peak = 1.0
    maxdd = 0.0
    for r in rets:
        eq *= 1 + r
        peak = max(peak, eq)
        maxdd = min(maxdd, eq / peak - 1)
    return {
        "n": len(trades),
        "win_pct": 100 * len(wins) / len(trades),
        "avg_ret_pct": 100 * mean,
        "expectancy_pct": 100 * mean,
        "sharpe_per_trade": (mean / sd) if sd else 0.0,
        "total_x": eq,
        "max_dd_pct": 100 * maxdd,
        "avg_hold_d": sum(t.hold for t in trades) / len(trades),
    }


def cmd_backtest(years: float) -> None:
    print(f"fetching {len(UNIVERSE)} symbols x ~{years}y daily bars (Alpaca IEX)...")
    data = fetch_bars(UNIVERSE, years)
    got = {s: len(b) for s, b in data.items() if b}
    print(f"  bars: {sum(got.values())} rows across {len(got)} symbols "
          f"(median {sorted(got.values())[len(got)//2] if got else 0}/symbol)\n")
    rows = []
    for key, (strat, entry_fn, exit_fn) in STRATS.items():
        all_trades: list[Trade] = []
        for sym, bars in data.items():
            if len(bars) < 210:
                continue
            all_trades += backtest_symbol(bars, entry_fn, exit_fn, strat.max_hold)
        rows.append((key, strat, stats(all_trades)))
    print("=" * 92)
    print(f"{'strategy':<16}{'trades':>7}{'win%':>7}{'avg%/t':>8}{'sharpe/t':>9}{'total x':>9}{'maxDD%':>8}{'hold':>6}")
    print("-" * 92)
    for key, _strat, st in sorted(rows, key=lambda r: r[2].get("expectancy_pct", -99), reverse=True):
        if st["n"] == 0:
            print(f"{key:<16}{'0':>7}  (no signals)")
            continue
        print(f"{key:<16}{st['n']:>7}{st['win_pct']:>7.1f}{st['avg_ret_pct']:>8.2f}"
              f"{st['sharpe_per_trade']:>9.2f}{st['total_x']:>9.2f}{st['max_dd_pct']:>8.1f}{st['avg_hold_d']:>6.1f}")
    print("=" * 92)
    for key, strat, _st in rows:
        print(f"  {key}: {strat.thesis}")


# ---- ledger -----------------------------------------------------------------
def load_ledger() -> list[dict[str, Any]]:
    if not LEDGER.exists():
        return []
    return [json.loads(line) for line in LEDGER.read_text().splitlines() if line.strip()]


def save_ledger(rows: list[dict[str, Any]]) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


# ---- live paper trading -----------------------------------------------------
def place_paper_order(symbol: str, notional: float, side: str, tag: str) -> dict[str, Any]:
    if "paper-api" not in PAPER_TRADE_URL:
        raise RuntimeError("refusing non-paper endpoint")
    payload = {
        "symbol": symbol,
        "notional": round(notional, 2),
        "side": side,
        "type": "market",
        "time_in_force": "day",
        "client_order_id": f"lab-{tag}-{uuid.uuid4().hex[:8]}",
    }
    with httpx.Client(timeout=_TIMEOUT) as client:
        r = client.post(f"{PAPER_TRADE_URL}/v2/orders", headers=_headers(), json=payload)
        if r.status_code >= 300:
            return {"error": r.text[:200]}
        return r.json()


def cmd_live(place: bool) -> None:
    now = datetime.now(tz=UTC).strftime("%Y-%m-%d")
    print(f"lab live run {now}  (place={place})\n")
    data = fetch_bars(UNIVERSE, years=1.2)
    ledger = load_ledger()
    open_by_key = {(r["strategy"], r["symbol"]) for r in ledger if r["status"] == "open"}
    open_count: dict[str, int] = {}
    for r in ledger:
        if r["status"] == "open":
            open_count[r["strategy"]] = open_count.get(r["strategy"], 0) + 1

    # 1) exits: check open positions against their strategy's exit rule
    exits = 0
    for r in ledger:
        if r["status"] != "open":
            continue
        bars = data.get(r["symbol"]) or []
        if len(bars) < 30:
            continue
        c = [b.c for b in bars]
        strat, _entry_fn, exit_fn = STRATS[r["strategy"]]
        # approximate held-days via calendar since entry
        held = (datetime.now(tz=UTC).date() - datetime.fromisoformat(r["entry_date"]).date()).days
        entry_i = max(0, len(c) - 1 - max(held, 1))
        done, reason = exit_fn(c, len(c) - 1, entry_i)
        if not done and held < strat.max_hold:
            continue
        px = latest_price(r["symbol"]) or c[-1]
        r["status"] = "closed"
        r["exit_date"] = now
        r["exit_price"] = px
        r["exit_reason"] = reason or "max_hold"
        r["pnl_pct"] = 100 * (px - r["entry_price"]) / r["entry_price"]
        r["pnl_usd"] = r["notional"] * (px - r["entry_price"]) / r["entry_price"]
        exits += 1
        print(f"  EXIT  {r['strategy']:<14} {r['symbol']:<6} {r['pnl_pct']:+6.2f}%  ({r['exit_reason']})")
        if place:
            res = place_paper_order(r["symbol"], r["notional"], "sell", f"{r['strategy']}-exit")
            r["exit_order_id"] = res.get("id", res.get("error"))

    # 2) entries: scan for new signals
    entries = 0
    signals: list[tuple[str, str, float]] = []
    for key, (strat, entry_fn, exit_fn) in STRATS.items():
        for sym, bars in data.items():
            if (key, sym) in open_by_key or len(bars) < 210:
                continue
            c = [b.c for b in bars]
            h = [b.h for b in bars]
            low = [b.low for b in bars]
            o = [b.o for b in bars]
            i = len(bars) - 1
            if entry_fn(c, h, low, o, i):
                if open_count.get(key, 0) >= MAX_OPEN_PER_STRATEGY:
                    continue
                signals.append((key, sym, c[i]))
                open_count[key] = open_count.get(key, 0) + 1

    for key, sym, px in signals:
        rec = {
            "id": uuid.uuid4().hex[:12],
            "strategy": key,
            "symbol": sym,
            "side": "buy",
            "entry_date": now,
            "entry_price": px,
            "notional": PER_POSITION_USD,
            "status": "open",
            "thesis": STRATS[key][0].thesis,
        }
        if place:
            res = place_paper_order(sym, PER_POSITION_USD, "buy", key)
            rec["entry_order_id"] = res.get("id", res.get("error"))
            rec["entry_status"] = res.get("status", "error")
        print(f"  ENTER {key:<14} {sym:<6} @ ~${px:.2f}  ${PER_POSITION_USD:.0f}"
              + (f"  [{rec.get('entry_status')}]" if place else "  (dry — pass --place)"))
        ledger.append(rec)
        entries += 1

    if place:
        save_ledger(ledger)
    else:
        print("  (dry preview — ledger not written; pass --place to persist + submit)")
    print(f"\n  {exits} exit(s), {entries} entry(ies). ledger: {LEDGER}")


# ---- report -----------------------------------------------------------------
def cmd_report() -> None:
    ledger = load_ledger()
    if not ledger:
        print("ledger empty — run `live --place` to seed it.")
        return
    closed = [r for r in ledger if r["status"] == "closed"]
    open_ = [r for r in ledger if r["status"] == "open"]
    print(f"LEDGER: {len(ledger)} trades — {len(open_)} open, {len(closed)} closed\n")
    by: dict[str, list[dict[str, Any]]] = {}
    for r in closed:
        by.setdefault(r["strategy"], []).append(r)
    print(f"{'strategy':<16}{'closed':>7}{'win%':>7}{'avg%':>8}{'total$':>10}")
    print("-" * 48)
    for key, rs in sorted(by.items()):
        wins = [r for r in rs if r.get("pnl_pct", 0) > 0]
        avg = sum(r["pnl_pct"] for r in rs) / len(rs)
        tot = sum(r.get("pnl_usd", 0) for r in rs)
        print(f"{key:<16}{len(rs):>7}{100*len(wins)/len(rs):>7.0f}{avg:>8.2f}{tot:>10.2f}")
    if open_:
        print("\nopen positions:")
        for r in open_:
            print(f"  {r['strategy']:<14} {r['symbol']:<6} @ ${r['entry_price']:.2f}  since {r['entry_date']}")


# ---- cli --------------------------------------------------------------------
def main() -> None:
    p = argparse.ArgumentParser(description="Alpaca paper strategy lab")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backtest")
    b.add_argument("--years", type=float, default=2.0)
    lv = sub.add_parser("live")
    lv.add_argument("--place", action="store_true", help="submit paper orders (default: dry)")
    sub.add_parser("report")
    args = p.parse_args()
    if args.cmd == "backtest":
        cmd_backtest(args.years)
    elif args.cmd == "live":
        cmd_live(args.place)
    elif args.cmd == "report":
        cmd_report()


if __name__ == "__main__":
    main()
