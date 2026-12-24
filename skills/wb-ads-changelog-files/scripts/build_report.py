#!/usr/bin/env python3
"""
Собирает HTML-отчёт из work/analysis.json (+ work/api.json для дневных мини-графиков).

  python scripts/build_report.py [--summary summary.md] [--out out/] [--work work]

--summary — текст резюме (3–6 предложений, абзацы через пустую строку, **жирный** поддерживается);
пишется моделью после чтения analysis.json. Без него блок резюме скрыт.
"""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path


def daily_series(api: dict, aid: int, period: dict, baseline_days: int) -> list[dict]:
    daily = (api.get("daily") or {}).get(str(aid)) or {}
    upd = (api.get("upd_daily") or {}).get(str(aid)) or {}
    p_start, p_end = date.fromisoformat(period["start"]), date.fromisoformat(period["end"])
    today = date.fromisoformat(period.get("today") or p_end.isoformat())
    start = p_start - timedelta(days=baseline_days)
    out = []
    d = start
    while d <= today:
        ds = d.isoformat()
        row = daily.get(ds) or {}
        spend = float(row.get("sum") or 0) or float(upd.get(ds) or 0)
        rev = float(row.get("sum_price") or 0)
        out.append({"date": ds, "spend": round(spend), "orders": int(row.get("orders") or 0),
                    "drr": round(spend / rev * 100, 1) if rev else (None if not spend else 999),
                    "phase": "p" if p_start <= d <= p_end else ("a" if d > p_end else "b")})
        d += timedelta(days=1)
    return out if any(x["spend"] for x in out) else []


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default="out")
    ap.add_argument("--summary")
    ap.add_argument("--template", default=str(Path(__file__).parent.parent / "assets" / "report_template.html"))
    args = ap.parse_args()
    work = Path(args.work)
    analysis = json.loads((work / "analysis.json").read_text())
    api = json.loads((work / "api.json").read_text()) if (work / "api.json").exists() else {}
    if args.summary:
        analysis["summary"] = Path(args.summary).read_text()
    bd = int((analysis.get("rules") or {}).get("baseline_days") or 7)
    for c in analysis.get("campaigns") or []:
        c["daily"] = daily_series(api, c["id"], analysis["period"], bd)
    tpl = Path(args.template).read_text()
    html = tpl.replace("__PERIOD__", analysis["period"]["label"]).replace(
        "__DATA__", json.dumps(analysis, ensure_ascii=False).replace("</", "<\\/"))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    p = analysis["period"]
    name = f"wb-ads-changelog-{p['start']}" + (f"_{p['end']}" if p["end"] != p["start"] else "") + ".html"
    out = out_dir / name
    out.write_text(html)
    print(out)


if __name__ == "__main__":
    main()
