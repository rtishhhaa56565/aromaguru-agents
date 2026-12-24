#!/usr/bin/env python3
"""
Склеивает историю изменений (work/history.json) со статистикой (work/api.json)
и выносит вердикт по каждому действию менеджера. Пишет work/analysis.json.

Пороги берутся из work/settings.json (ключ "rules"), значения по умолчанию ниже.
Правила описаны в references/verdict-rules.md — если меняешь логику, обнови и файл.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

DEFAULT_RULES = {
    "drr_target": 15.0,        # потолок ДРР, % — выше него РК считается убыточной
    "drr_scale": 10.0,         # ниже этого ДРР РК считается прибыльной — можно масштабировать
    "min_spend": 300.0,        # минимальный расход за базу (7 дней), чтобы судить о ДРР
    "min_spend_inaction": 500.0,  # минимальный расход за период для блока «Бездействие»
    "cpm_max": None,           # потолок ставки CPM, ₽ (None — не проверять)
    "cpc_max": None,           # потолок ставки CPC, ₽
    "whitelist_clusters": [],  # кластеры, которые нельзя минусовать / обнулять
    "baseline_days": 7,
}

VERDICT_ORDER = {"bad": 0, "warn": 1, "early": 2, "ok": 3, "neutral": 4}
CATEGORY_PRIORITY = ["status", "bid_nm", "bid_cluster", "minus", "placement", "nms", "autotopup", "other"]
CATEGORY_RU = {"status": "статус", "bid_nm": "ставка на товар", "bid_cluster": "ставка на кластер",
               "minus": "минус-фразы", "placement": "зона показов", "nms": "товары в РК",
               "autotopup": "автопополнение", "other": "прочее"}


def fmt_money(x: float | None) -> str:
    return "—" if x is None else f"{x:,.0f}".replace(",", " ") + " ₽"


def agg(daily: dict[str, dict], upd: dict[str, float], days: list[str]) -> dict:
    spend = revenue = 0.0
    orders = clicks = views = atbs = 0
    n = n_full = 0
    for d in days:
        row = daily.get(d)
        s_upd = upd.get(d)
        if row is None and s_upd is None:
            continue
        n += 1
        n_full += 1 if row is not None else 0
        row = row or {}
        s = float(row.get("sum") or 0)
        if s == 0 and s_upd:
            s = float(s_upd)  # fullstats за текущий день отдаёт расход 0 — берём списания
        spend += s
        revenue += float(row.get("sum_price") or 0)
        orders += int(row.get("orders") or 0)
        clicks += int(row.get("clicks") or 0)
        views += int(row.get("views") or 0)
        atbs += int(row.get("atbs") or 0)
    drr = round(spend / revenue * 100, 1) if revenue else None
    no_rev = spend > 0 and revenue == 0 and n_full > 0  # без строки fullstats выручка просто неизвестна
    return {"days": n, "days_full": n_full, "spend": round(spend, 2), "revenue": round(revenue, 2),
            "orders": orders if n_full else None, "orders_known": n_full > 0,
            "drr_label": (f"{drr:g}%" if drr is not None else ("∞" if no_rev else "—")), "no_revenue": no_rev,
            "clicks": clicks, "views": views, "atbs": atbs,
            "drr": drr, "cpo": round(spend / orders, 0) if orders else None,
            "ctr": round(clicks / views * 100, 2) if views else None,
            "cpc": round(spend / clicks, 2) if clicks else None}


def drr_over(base: dict, threshold: float) -> bool:
    """ДРР выше порога: либо число выше, либо расход есть, а выручки нет (ДРР = ∞)."""
    return base.get("no_revenue") or (base.get("drr") is not None and base["drr"] > threshold)


def daterange(a: date, b: date) -> list[str]:
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


def verdict_bid(direction: str, base: dict, rules: dict, after_num, payment_type, is_cluster: bool,
                cluster: str | None) -> tuple[str, str]:
    t, s, m = rules["drr_target"], rules["drr_scale"], rules["min_spend"]
    wl = {w.strip().lower() for w in rules.get("whitelist_clusters") or []}
    if is_cluster and cluster and cluster.strip().lower() in wl and direction == "down" and (after_num in (0, None)):
        return "bad", f"кластер «{cluster}» в белом списке — обнулять/минусовать нельзя"
    cap = rules.get("cpm_max") if payment_type == "cpm" else rules.get("cpc_max")
    if direction == "up" and cap and after_num and after_num > cap:
        return "bad", f"ставка {after_num:g} ₽ выше потолка {cap:g} ₽"
    if base["days"] == 0:
        return "neutral", "статистики по РК нет — обоснованность не оценить"
    if base["spend"] < m or base["days"] < 2 or not base["orders_known"]:
        return "neutral", f"мало данных за базу ({fmt_money(base['spend'])} за {base['days']} дн.) — судить не по чему"
    drr, dl, nd = base["drr"], base["drr_label"], base["days"]
    if direction == "up":
        if base["orders"] == 0:
            return "bad", f"подняли ставку РК без заказов ({fmt_money(base['spend'])} за {nd} дн., 0 заказов)"
        if drr_over(base, t):
            return "bad", f"подняли ставку при ДРР {dl} > потолка {t:g}%"
        if drr is not None and drr <= s:
            return "ok", f"масштабирование прибыльной РК (ДРР {dl} ≤ {s:g}% за {nd} дн.)"
        return "warn", f"ДРР {dl} в серой зоне ({s:g}–{t:g}%) — рост ставки не очевиден"
    # down
    if base["orders"] == 0:
        return "ok", f"РК без заказов при расходе {fmt_money(base['spend'])} за {nd} дн. — понижение оправдано"
    if drr_over(base, t):
        return "ok", f"ДРР {dl} > потолка {t:g}% — понижение оправдано"
    if drr is not None and drr <= s:
        return "warn", f"режем прибыльную РК (ДРР {dl} ≤ {s:g}%, {base['orders']} зак. за {nd} дн.)"
    return "neutral", f"ДРР {dl} в серой зоне — понижение допустимо"


def verdict_status(after: str, base: dict, rules: dict) -> tuple[str, str]:
    t, s, m = rules["drr_target"], rules["drr_scale"], rules["min_spend"]
    a = (after or "").lower()
    stopping = any(k in a for k in ("пауз", "приостан", "заверш", "останов", "отмен"))
    if base["days"] == 0:
        return "neutral", "статистики по РК нет — обоснованность не оценить"
    if base["spend"] < m or base["days"] < 2 or not base["orders_known"]:
        return "neutral", f"мало данных за базу ({fmt_money(base['spend'])} за {base['days']} дн.) — судить не по чему"
    drr, dl, nd = base["drr"], base["drr_label"], base["days"]
    if stopping:
        if base["orders"] == 0:
            return "ok", f"остановили РК без заказов ({fmt_money(base['spend'])} за {nd} дн.)"
        if drr_over(base, t):
            return "ok", f"остановили при ДРР {dl} > {t:g}%"
        if drr is not None and drr <= s:
            return "bad", f"остановили прибыльную РК (ДРР {dl}, {base['orders']} зак. за {nd} дн.)"
        return "warn", f"остановили РК с ДРР {dl} в серой зоне"
    # запуск / возобновление
    if drr_over(base, t):
        return "warn", f"возобновили РК, у которой ДРР был {dl} > {t:g}%"
    if base["orders"] == 0 and base["spend"] >= m:
        return "warn", "возобновили РК, которая раньше тратила без заказов"
    return "ok", f"возобновили РК с ДРР {dl}" if drr is not None else "возобновили РК"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--period", help="today | yesterday | YYYY-MM-DD | A..B — нужен только если нет work/api.json (режим без токена)")
    args = ap.parse_args()
    work = Path(args.work)
    hist = json.loads((work / "history.json").read_text())
    api_path = work / "api.json"
    if api_path.exists():
        api = json.loads(api_path.read_text())
    else:
        if not args.period:
            raise SystemExit("Нет work/api.json — укажи --period (режим без токена: только лента, без вердиктов по ДРР)")
        from collect import parse_period, MSK  # noqa: WPS433
        a, b, label = parse_period(args.period)
        api = {"period": {"start": a.isoformat(), "end": b.isoformat(), "label": label,
                          "today": datetime.now(MSK).date().isoformat()}, "campaigns": {}, "candidates": []}
    has_stats = bool(api.get("daily")) or bool(api.get("upd_daily"))
    has_campaigns = bool(api.get("campaigns"))
    rules = dict(DEFAULT_RULES)
    sp = work / "settings.json"
    if sp.exists():
        rules.update((json.loads(sp.read_text()).get("rules") or {}))

    period = api["period"]
    p_start, p_end = date.fromisoformat(period["start"]), date.fromisoformat(period["end"])
    today = date.fromisoformat(period.get("today") or datetime.now().date().isoformat())
    campaigns = api.get("campaigns") or {}
    daily_all = api.get("daily") or {}
    upd_all = api.get("upd_daily") or {}
    cards = hist.get("cards") or {}
    events = [e for e in hist.get("events") or [] if period["start"] <= e["date"] <= period["end"]]
    notes: list[str] = []

    # ---- группировка событий в действия (одна РК, один источник, одна минута) ----
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for e in events:
        groups[(e["advert_id"], e["actor"], e["ts"][:16])].append(e)

    def campaign_info(aid: int) -> dict:
        c = campaigns.get(str(aid)) or {}
        card = cards.get(str(aid)) or {}
        card_bid = {"ставка ручная": "manual", "ставка единая": "unified"}.get((card.get("Тип кампании") or "").lower())
        return {"id": aid, "name": c.get("name") or card.get("Название") or f"РК {aid}",
                "type_ru": c.get("type_ru") or "",
                "status_ru": c.get("status_ru") or "", "status": c.get("status"),
                "payment_type": c.get("payment_type") or (card.get("Модель оплаты") or "").lower() or None,
                "bid_type": c.get("bid_type") or card_bid,
                "created": c.get("created") or card.get("Дата создания"),
                "nm_ids": c.get("nm_ids") or [], "subjects": c.get("subjects") or [],
                "zones": card.get("Актуальные зоны показов")}

    actions: list[dict] = []
    for (aid, actor, minute), evs in groups.items():
        evs.sort(key=lambda e: CATEGORY_PRIORITY.index(e["category"]) if e["category"] in CATEGORY_PRIORITY else 99)
        day = date.fromisoformat(evs[0]["date"])
        info = campaign_info(aid)
        daily = daily_all.get(str(aid)) or {}
        upd = upd_all.get(str(aid)) or {}
        base_days = daterange(day - timedelta(days=rules["baseline_days"]), day - timedelta(days=1))
        base = agg(daily, upd, base_days)
        same_day = agg(daily, upd, [day.isoformat()])
        after_days = daterange(day + timedelta(days=1), today) if day < today else []
        after = agg(daily, upd, after_days) if after_days else None
        cats = {e["category"] for e in evs}
        created = (info.get("created") or "")[:16].replace("T", " ") == minute or (
            "status" in cats and "nms" in cats and any(e["before"] in ("[]", "") for e in evs if e["category"] == "nms"))
        primary = evs[0]
        kind = "created" if created else primary["category"]
        verdict, reason = "neutral", ""
        title = ""
        if kind == "created":
            title = "Создана кампания"
            verdict, reason = "neutral", "новая РК — оценивать по метрикам следующих дней"
        elif kind == "status":
            title = f"Статус: {primary['before'] or '…'} → {primary['after']}"
            verdict, reason = verdict_status(primary["after"], base, rules)
        elif kind in ("bid_nm", "bid_cluster"):
            bids = [e for e in evs if e["category"] == kind and e["delta"] is not None]
            ups = [e for e in bids if e["delta"] > 0]
            downs = [e for e in bids if e["delta"] < 0]
            direction = "up" if len(ups) >= len(downs) else "down"
            sample = (ups or downs or bids or [primary])[0]
            what = "ставка на кластер" if kind == "bid_cluster" else {
                "search": "ставка в поиске", "recommendations": "ставка в рекомендациях",
                "unified": "единая ставка"}.get(sample.get("placement") or "", "ставка")
            arrow = "↑" if direction == "up" else "↓"
            if len(bids) == 1:
                title = f"{what.capitalize()} {arrow} {sample['before']} → {sample['after']} ₽"
                if kind == "bid_cluster" and sample.get("cluster"):
                    title += f" · «{sample['cluster']}»"
            else:
                title = f"{what.capitalize()} {arrow} по {len(bids)} {'кластерам' if kind == 'bid_cluster' else 'товарам'}"
                if ups and downs:
                    title = f"{what.capitalize()}: {len(ups)} ↑ и {len(downs)} ↓"
            verdict, reason = verdict_bid(direction, base, rules, sample.get("after_num"),
                                          info.get("payment_type"), kind == "bid_cluster", sample.get("cluster"))
            if kind == "bid_cluster" and verdict in ("ok", "warn", "bad") and "белом списке" not in reason and "потолка" not in reason:
                reason += " (оценка по ДРР всей РК — по кластеру WB заказы не отдаёт)"
        elif kind == "minus":
            wl = {w.strip().lower() for w in rules.get("whitelist_clusters") or []}
            hit = [e for e in evs if (e.get("cluster") or e.get("after") or "").strip().lower() in wl]
            title = f"Минус-фразы: {len(evs)} изм."
            verdict, reason = ("bad", f"в минус ушёл кластер из белого списка: {hit[0].get('cluster') or hit[0].get('after')}") if hit else ("neutral", "чистка запросов")
        elif kind == "placement":
            title = "; ".join(f"{e['what']}: {e['before'] or '…'} → {e['after']}" for e in evs if e["category"] == "placement")
            verdict, reason = "neutral", "смена зоны показов — эффект смотреть по CTR/ДРР следующих дней"
        elif kind == "nms":
            title = "Изменён список товаров"
            verdict, reason = "neutral", "состав РК изменён"
        elif kind == "autotopup":
            title = "Настройки автопополнения"
            lim = [e for e in evs if "лимит" in e["what"].lower() and e["delta"] and e["delta"] > 0]
            if lim and drr_over(base, rules["drr_target"]):
                verdict, reason = "warn", f"подняли лимит автопополнения при ДРР {base['drr_label']} > {rules['drr_target']:g}%"
            else:
                verdict, reason = "neutral", "бюджетная настройка"
        else:
            title = primary["what"] or primary["change"] or "Изменение"
        if not has_stats:
            effect_note = None
        elif day >= today:
            effect_note = "эффект оценивать рано — действие сегодня"
        elif after is not None and after["days"] == 0:
            effect_note = "после действия данных ещё нет"
        elif after_days == [today.isoformat()]:
            effect_note = f"после: только сегодня (неполный день) — {fmt_money(after['spend'])}" + (f", {after['orders']} зак., ДРР {after['drr_label']}" if after["orders_known"] else ", заказы за сегодня ещё неизвестны")
        elif after is not None and after["days"]:
            effect_note = (f"после ({after['days']} дн.): {fmt_money(after['spend'])}, {after['orders'] if after['orders_known'] else '?'} зак., "
                           f"ДРР {after['drr_label']} против {base['drr_label']} до")
        else:
            effect_note = None
        actions.append({
            "advert_id": aid, "campaign": info, "actor": actor, "ts": evs[0]["ts"], "date": evs[0]["date"],
            "kind": kind, "kind_ru": "создание РК" if kind == "created" else CATEGORY_RU.get(kind, kind),
            "title": title, "verdict": verdict, "reason": reason, "effect_note": effect_note,
            "events": evs, "n_events": len(evs),
            "base": base, "same_day": same_day, "after": after,
        })
    actions.sort(key=lambda a: a["ts"])

    manager = [a for a in actions if a["actor"] == "manager"]
    automation = [a for a in actions if a["actor"] != "manager"]

    # Ручную ставку перезаписал биддер/автозадача: ищем ближайшее API-событие той же РК,
    # того же товара/кластера и зоны после ручного. Если это случилось за пару часов —
    # правка менеджера фактически не сработала, и об этом надо сказать прямо.
    api_events_all = [e for e in hist.get("events") or [] if e["actor"] != "manager"]
    for a in manager:
        if a["kind"] not in ("bid_nm", "bid_cluster"):
            continue
        hits = []
        for e in a["events"]:
            if e["category"] not in ("bid_nm", "bid_cluster"):
                continue
            nxt = [x for x in api_events_all if x["advert_id"] == a["advert_id"] and x["category"] == e["category"]
                   and x["nm_id"] == e["nm_id"] and (x.get("cluster") or None) == (e.get("cluster") or None)
                   and (x.get("placement") or None) == (e.get("placement") or None) and x["ts"] > e["ts"]]
            if not nxt:
                continue
            x = min(nxt, key=lambda z: z["ts"])
            try:
                mins = int((datetime.fromisoformat(x["ts"]) - datetime.fromisoformat(e["ts"])).total_seconds() // 60)
            except ValueError:
                mins = None
            hits.append({"ts": x["ts"], "after": x["after"], "minutes": mins, "source": x["source"]})
        if hits:
            h = min(hits, key=lambda z: z["ts"])
            a["overwritten"] = h
            if h["minutes"] is not None and h["minutes"] <= 240:
                note = f"Через {h['minutes']} мин ставку перезаписал «{h['source']}» (→ {h['after']} ₽) — ручная правка не сработала"
                a["reason"] = note if not has_stats else f"{a['reason']}. {note}"
                if a["verdict"] in ("ok", "neutral"):
                    a["verdict"] = "warn"

    # «метания»: по одной РК в периоде и ↑ и ↓ ставок руками
    flip: dict[int, set] = defaultdict(set)
    for a in manager:
        if a["kind"] in ("bid_nm", "bid_cluster"):
            for e in a["events"]:
                if e["delta"]:
                    flip[a["advert_id"]].add("up" if e["delta"] > 0 else "down")
    flip_ids = {k for k, v in flip.items() if len(v) == 2}

    # ---- карточки РК с действиями менеджера ----
    by_campaign: dict[int, list[dict]] = defaultdict(list)
    for a in manager:
        by_campaign[a["advert_id"]].append(a)
    period_days = daterange(p_start, p_end)
    camp_cards = []
    for aid, acts in by_campaign.items():
        info = campaign_info(aid)
        daily = daily_all.get(str(aid)) or {}
        upd = upd_all.get(str(aid)) or {}
        base = agg(daily, upd, daterange(p_start - timedelta(days=rules["baseline_days"]), p_start - timedelta(days=1)))
        per = agg(daily, upd, period_days)
        after_days = daterange(p_end + timedelta(days=1), today) if p_end < today else []
        after = agg(daily, upd, after_days) if after_days else None
        worst = min(acts, key=lambda a: VERDICT_ORDER[a["verdict"]])["verdict"]
        api_acts = [a for a in automation if a["advert_id"] == aid]
        camp_cards.append({**info, "actions": acts, "n_actions": len(acts), "worst": worst,
                           "flip": aid in flip_ids, "base": base, "period": per, "after": after,
                           "api_events": sum(a["n_events"] for a in api_acts)})
    camp_cards.sort(key=lambda c: (VERDICT_ORDER[c["worst"]], -c["period"]["spend"]))

    # ---- бездействие: активные РК с проблемой в периоде, которых менеджер не трогал ----
    inaction = []
    touched = set(by_campaign)
    for aid_s, c in campaigns.items():
        aid = int(aid_s)
        if aid in touched:
            continue
        daily = daily_all.get(aid_s) or {}
        upd = upd_all.get(aid_s) or {}
        per = agg(daily, upd, period_days)
        if per["spend"] < rules["min_spend_inaction"]:
            continue
        reason = None
        if not per["orders_known"]:
            continue
        if per["orders"] == 0:
            reason = f"{fmt_money(per['spend'])} без единого заказа"
        elif drr_over(per, rules["drr_target"]):
            reason = f"ДРР {per['drr_label']} > потолка {rules['drr_target']:g}%"
        if not reason:
            continue
        api_acts = [a for a in automation if a["advert_id"] == aid]
        inaction.append({**campaign_info(aid), "period": per, "reason": reason,
                         "api_events": sum(a["n_events"] for a in api_acts),
                         "severity": "bad" if per["orders"] == 0 else "warn"})
    inaction.sort(key=lambda x: -x["period"]["spend"])

    # ---- автоматика: сводка по РК ----
    auto_summary = []
    by_auto: dict[int, list[dict]] = defaultdict(list)
    for a in automation:
        by_auto[a["advert_id"]].append(a)
    for aid, acts in by_auto.items():
        evs = [e for a in acts for e in a["events"]]
        kinds: dict[str, int] = defaultdict(int)
        for e in evs:
            kinds[CATEGORY_RU.get(e["category"], e["category"])] += 1
        bids = [e["after_num"] for e in evs if e["category"] in ("bid_nm", "bid_cluster") and e["after_num"] is not None]
        series = [[e["ts"][11:16], e["after_num"]] for e in evs if e["category"] == "bid_nm" and e["after_num"] is not None]
        auto_summary.append({**campaign_info(aid), "n_events": len(evs), "kinds": dict(kinds), "series": series[:200],
                             "bid_min": min(bids) if bids else None, "bid_max": max(bids) if bids else None,
                             "first": evs[0]["ts"], "last": evs[-1]["ts"],
                             "sources": sorted({e["source"] for e in evs})})
    auto_summary.sort(key=lambda x: -x["n_events"])

    # ---- заметки о полноте данных ----
    cand = set(api.get("candidates") or [])
    missing = sorted(cand - {int(k) for k in cards})
    ghosts = sorted(x for x in missing if str(x) not in campaigns)
    missing = [x for x in missing if x not in ghosts]
    if missing:
        notes.append(f"История не скачана по {len(missing)} РК из кандидатов: {', '.join(map(str, missing))}")
    if ghosts:
        notes.append(f"Кандидаты без карточки в /adverts (вероятно удалены или архив): {', '.join(map(str, ghosts))}")
    if not has_stats:
        notes.append("Статистика не собрана (нет токена / api.json) — только лента изменений, вердикты «мало данных», блок «Бездействие» пуст не потому, что всё хорошо")
    mism = hist.get("label_mismatch") or 0
    if mism:
        notes.append(f"В выгрузке {mism} строк, где подпись «Увеличилась/Уменьшилась» противоречит числам «Было → Стало» — верим числам")
    if p_end >= today:
        notes.append("Период включает сегодня: расход за сегодня взят из списаний (upd), заказы — неполные")
    hist_windows = {v.get("Период выгрузки") for v in cards.values() if v.get("Период выгрузки")}
    if hist_windows:
        notes.append("Окно истории в ЛК — 30 дней: " + "; ".join(sorted(hist_windows))[:120])

    kpi = {
        "manager_actions": len(manager), "manager_events": sum(a["n_events"] for a in manager),
        "api_events": sum(a["n_events"] for a in automation), "api_actions": len(automation),
        "campaigns_touched": len(by_campaign), "campaigns_total": len(campaigns),
        "campaigns_active": sum(1 for c in campaigns.values() if c.get("status") == 9),
        "bids_up": sum(1 for a in manager if a["kind"] != "created" for e in a["events"] if e["category"] in ("bid_nm", "bid_cluster") and (e["delta"] or 0) > 0),
        "bids_down": sum(1 for a in manager if a["kind"] != "created" for e in a["events"] if e["category"] in ("bid_nm", "bid_cluster") and (e["delta"] or 0) < 0),
        "overwritten": sum(1 for a in manager if a.get("overwritten")),
        "has_stats": has_stats, "has_campaigns": has_campaigns,
        "pauses": sum(1 for a in manager if a["kind"] == "status" and any(k in (a["events"][0]["after"] or "").lower() for k in ("пауз", "приостан", "заверш"))),
        "starts": sum(1 for a in manager if a["kind"] == "status" and "актив" in (a["events"][0]["after"] or "").lower()),
        "created": sum(1 for a in manager if a["kind"] == "created"),
        "verdicts": {k: sum(1 for a in manager if a["verdict"] == k) for k in VERDICT_ORDER},
        "inaction": len(inaction),
    }
    out = {"generated_at": datetime.now().isoformat(timespec="seconds"), "period": period, "rules": rules,
           "kpi": kpi, "campaigns": camp_cards, "timeline": manager, "inaction": inaction,
           "automation": auto_summary, "notes": notes, "summary": ""}
    (work / "analysis.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({"kpi": kpi, "notes": notes}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
