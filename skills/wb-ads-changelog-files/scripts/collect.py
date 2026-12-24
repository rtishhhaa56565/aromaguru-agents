#!/usr/bin/env python3
"""
Сбор данных из WB Promotion API для отчёта «что менеджер поменял в рекламе».

Два шага (оба пишут в work/api.json, второй дополняет первый):

  python scripts/collect.py campaigns --period yesterday [--token …] [--work work]
      → список РК, их текущее состояние и кандидаты на скачивание истории
        (changeTime попадает в период ± 1 день). Печатает кандидатов в stdout.

  python scripts/collect.py stats [--ids 1,2,3] [--clusters]
      → fullstats по дням за [начало периода − 7 дней … сегодня] по активным РК
        и по всем РК из --ids (те, у кого нашлись события), плюс списания upd
        за тот же интервал (нужны для расхода за сегодня — fullstats его не отдаёт).
        --clusters дополнительно тянет /normquery/stats по РК из --ids (медленно: 6 с/РК).

Период: today | yesterday | YYYY-MM-DD | YYYY-MM-DD..YYYY-MM-DD (даты по Москве).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from wb_api import Client, STATUS_RU, TYPE_RU, resolve_token  # noqa: E402

MSK = ZoneInfo("Europe/Moscow")
BASELINE_DAYS = 7


def parse_period(spec: str) -> tuple[date, date, str]:
    today = datetime.now(MSK).date()
    spec = (spec or "yesterday").strip().lower()
    if spec == "today":
        return today, today, "сегодня"
    if spec == "yesterday":
        d = today - timedelta(days=1)
        return d, d, "вчера"
    if ".." in spec:
        a, b = spec.split("..", 1)
        return date.fromisoformat(a), date.fromisoformat(b), f"{a} — {b}"
    d = date.fromisoformat(spec)
    return d, d, d.isoformat()


def load(work: Path) -> dict:
    p = work / "api.json"
    return json.loads(p.read_text()) if p.exists() else {}


def save(work: Path, data: dict) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / "api.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))


def cmd_campaigns(args: argparse.Namespace) -> None:
    work = Path(args.work)
    client = Client(resolve_token(args.token, work))
    start, end, label = parse_period(args.period)
    today = datetime.now(MSK).date()

    cnt = client.promotion_count()
    buckets = cnt.get("adverts") or []
    meta: dict[int, dict] = {}
    for b in buckets:
        for a in b.get("advert_list") or []:
            aid = a.get("advertId")
            if isinstance(aid, int):
                meta[aid] = {"type": b.get("type"), "status": b.get("status"),
                             "changeTime": a.get("changeTime")}
    ids = sorted(meta)
    client.log(f"РК в кабинете: {len(ids)}")

    details = client.adverts(ids) if ids else []
    campaigns: dict[str, dict] = {}
    for c in details:
        aid = c.get("id")
        s = c.get("settings") or {}
        ts = c.get("timestamps") or {}
        nm_settings = c.get("nm_settings") or []
        nm_ids = [n.get("nm_id") for n in nm_settings if isinstance(n.get("nm_id"), int)]
        bids = {}
        for n in nm_settings:
            for k, v in (n.get("bids_kopecks") or {}).items():
                bids.setdefault(k, {})[str(n.get("nm_id"))] = round(int(v) / 100, 2)
        m = meta.get(aid, {})
        campaigns[str(aid)] = {
            "id": aid,
            "name": s.get("name") or f"РК {aid}",
            "type": m.get("type"), "type_ru": TYPE_RU.get(m.get("type"), str(m.get("type"))),
            "status": c.get("status", m.get("status")),
            "status_ru": STATUS_RU.get(c.get("status", m.get("status")), "?"),
            "bid_type": c.get("bid_type"),
            "payment_type": s.get("payment_type"),
            "placements": s.get("placements") or {},
            "nm_ids": nm_ids,
            "subjects": sorted({(n.get("subject") or {}).get("name") for n in nm_settings
                                if (n.get("subject") or {}).get("name")}),
            "bids_rub": bids,
            "changeTime": m.get("changeTime"),
            "created": ts.get("created"), "updated": ts.get("updated"), "started": ts.get("started"),
        }
    # РК, которых нет в adverts (например удалённые) — оставляем каркас из count
    for aid, m in meta.items():
        campaigns.setdefault(str(aid), {"id": aid, "name": f"РК {aid}", "type": m.get("type"),
                                        "type_ru": TYPE_RU.get(m.get("type"), "?"),
                                        "status": m.get("status"),
                                        "status_ru": STATUS_RU.get(m.get("status"), "?"),
                                        "changeTime": m.get("changeTime"), "nm_ids": [], "bids_rub": {}})

    # Кандидаты на скачивание истории: changeTime в [start−1 день, конец] — changeTime
    # обновляется при любой правке РК, но не говорит, что именно менялось.
    lo = start - timedelta(days=1)
    candidates = []
    for aid, c in campaigns.items():
        ct = c.get("changeTime")
        if not ct:
            continue
        try:
            d = datetime.fromisoformat(ct.replace("Z", "+00:00")).astimezone(MSK).date()
        except ValueError:
            continue
        if lo <= d <= max(end, today):
            candidates.append(int(aid))
    candidates.sort()

    data = load(work)
    data.update({
        "generated_at": datetime.now(MSK).isoformat(timespec="seconds"),
        "period": {"start": start.isoformat(), "end": end.isoformat(), "label": label,
                   "today": today.isoformat()},
        "campaigns": campaigns,
        "candidates": candidates,
    })
    save(work, data)
    active = [int(a) for a, c in campaigns.items() if c.get("status") == 9]
    print(json.dumps({"period": data["period"], "campaigns_total": len(campaigns),
                      "active": len(active), "candidates": candidates}, ensure_ascii=False))


def cmd_stats(args: argparse.Namespace) -> None:
    work = Path(args.work)
    data = load(work)
    if not data.get("campaigns"):
        sys.exit("Сначала: collect.py campaigns")
    client = Client(resolve_token(args.token, work))
    start = date.fromisoformat(data["period"]["start"])
    today = datetime.now(MSK).date()
    begin = max(start - timedelta(days=BASELINE_DAYS), today - timedelta(days=30))
    extra = [int(x) for x in (args.ids or "").split(",") if x.strip().isdigit()]
    active = [int(a) for a, c in data["campaigns"].items() if c.get("status") in (9, 11)]
    ids = sorted(set(active) | set(extra))
    client.log(f"fullstats: {len(ids)} РК, {begin} → {today}")

    daily: dict[str, dict[str, dict]] = {}
    totals: dict[str, dict] = {}
    for row in client.fullstats(ids, begin.isoformat(), today.isoformat()):
        aid = str(row.get("advertId"))
        totals[aid] = {k: row.get(k) for k in ("views", "clicks", "ctr", "cpc", "sum", "orders",
                                                 "sum_price", "atbs", "shks", "canceled")}
        for d in row.get("days") or []:
            ds = str(d.get("date"))[:10]
            daily.setdefault(aid, {})[ds] = {k: d.get(k, 0) or 0 for k in
                                             ("views", "clicks", "sum", "orders", "sum_price", "atbs", "shks")}

    # Списания (upd): единственный источник расхода за текущий день.
    upd_daily: dict[str, dict[str, float]] = {}
    for u in client.upd(begin.isoformat(), today.isoformat()):
        aid = str(u.get("advertId"))
        ts = u.get("updTime") or ""
        ds = ts[:10]
        if not ds:
            continue
        upd_daily.setdefault(aid, {})[ds] = round(upd_daily.get(aid, {}).get(ds, 0) + float(u.get("updSum") or 0), 2)

    clusters: dict[str, list] = {}
    if args.clusters:
        for aid in extra:
            c = data["campaigns"].get(str(aid)) or {}
            items = [{"advert_id": aid, "nm_id": n} for n in (c.get("nm_ids") or [])[:100]]
            if not items:
                continue
            try:
                res = client.normquery_stats(items, (start - timedelta(days=BASELINE_DAYS)).isoformat(),
                                             today.isoformat())
            except Exception as e:  # noqa: BLE001
                client.log(f"  кластеры РК {aid}: {e}")
                continue
            rows = []
            if isinstance(res, dict):
                for key in ("clusters", "stats", "items"):
                    val = res.get(key)
                    if isinstance(val, list):
                        rows = val
                        break
            clusters[str(aid)] = rows

    data.update({"stats_window": {"begin": begin.isoformat(), "end": today.isoformat()},
                 "daily": daily, "totals": totals, "upd_daily": upd_daily, "clusters": clusters})
    save(work, data)
    print(json.dumps({"stats_for": len(ids), "with_daily": len(daily), "upd_campaigns": len(upd_daily),
                      "clusters": len(clusters)}, ensure_ascii=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["campaigns", "stats"])
    ap.add_argument("--period", default="yesterday")
    ap.add_argument("--ids", default="")
    ap.add_argument("--clusters", action="store_true")
    ap.add_argument("--token")
    ap.add_argument("--work", default="work")
    args = ap.parse_args()
    (cmd_campaigns if args.cmd == "campaigns" else cmd_stats)(args)


if __name__ == "__main__":
    main()
