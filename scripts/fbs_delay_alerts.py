#!/usr/bin/env python3
import os, json, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

CLIENT_ID_PATH = "/home/box/agent-data/romaguru/catalog.json"
WAREHOUSE_ID = 1020005028184400
BASE = "https://api-seller.ozon.ru"
MSK = timezone(timedelta(hours=3))
NSK = timezone(timedelta(hours=7))
AWAITING = {"awaiting_packaging", "awaiting_deliver"}
STATUS_RU = {
    "awaiting_packaging": "ожидает сборки",
    "awaiting_deliver": "ожидает отгрузки",
}

def load_client_id():
    with open(CLIENT_ID_PATH, "r", encoding="utf-8") as f:
        chunk = f.read(4096)
    for line in chunk.splitlines():
        if "ozon_client_id" in line:
            part = line.split(":", 1)[1].strip().rstrip(",").strip().strip('"')
            if part:
                return part
    raise RuntimeError("ozon_client_id not found in catalog.json")

def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def parse_dt(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None

def fmt_both(dt):
    if not dt:
        return "нет данных"
    return (
        dt.astimezone(NSK).strftime("%d.%m.%Y %H:%M НСК")
        + " / "
        + dt.astimezone(MSK).strftime("%d.%m.%Y %H:%M МСК")
    )

def hours_phrase(delta_sec):
    late = delta_sec < 0
    sec = abs(delta_sec)
    h, rem = divmod(int(sec), 3600)
    m = rem // 60
    if h <= 0:
        bit = f"{m} мин"
    elif m == 0:
        bit = f"{h} ч"
    else:
        bit = f"{h} ч {m} мин"
    if late:
        return f"опоздали на {bit}"
    return f"осталось {bit}"

def safe_err(data):
    if isinstance(data, dict):
        return {k: v for k, v in data.items() if "key" not in str(k).lower()}
    return data

def api(path, body, api_key, client_id):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode(),
        headers={
            "Client-Id": client_id,
            "Api-Key": api_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"message": raw[:500]}
        return e.code, parsed
    except Exception as e:
        return 0, {"error": type(e).__name__, "message": str(e)}

def paginate(path, base_body, api_key, client_id):
    postings = []
    cursor = ""
    pages = 0
    last_status, last_data = 0, None
    while True:
        pages += 1
        body = json.loads(json.dumps(base_body))
        body["cursor"] = cursor
        status, data = api(path, body, api_key, client_id)
        last_status, last_data = status, data
        if status in (401, 403) or status >= 400 or not isinstance(data, dict):
            return status, data, postings, pages
        batch = data.get("postings") or (data.get("result") or {}).get("postings") or []
        postings.extend(batch)
        has_next = data.get("has_next")
        if has_next is None:
            has_next = (data.get("result") or {}).get("has_next")
        cursor = data.get("cursor") or (data.get("result") or {}).get("cursor") or ""
        if not has_next or not cursor or pages >= 50:
            return status, data, postings, pages

def products_str(p):
    products = p.get("products") or []
    if not products:
        return "товары не указаны"
    parts = []
    for prod in products:
        offer = prod.get("offer_id") or prod.get("offerId") or "без артикула"
        qty = prod.get("quantity") or 0
        parts.append(f"{offer} × {qty}")
    return ", ".join(parts)

def main():
    now = datetime.now(timezone.utc)
    now_msk = now.astimezone(MSK)
    now_nsk = now.astimezone(NSK)
    today_msk = now_msk.date()
    cutoff_msk = datetime(today_msk.year, today_msk.month, today_msk.day, 12, 0, tzinfo=MSK)
    pickup_start = datetime(today_msk.year, today_msk.month, today_msk.day, 13, 0, tzinfo=MSK)
    pickup_end = datetime(today_msk.year, today_msk.month, today_msk.day, 18, 0, tzinfo=MSK)
    window = "afternoon" if now_nsk.hour < 18 else "evening"

    out = {
        "ok": False,
        "auth_failed": False,
        "error": None,
        "window": window,
        "now_nsk": now_nsk.strftime("%d.%m.%Y %H:%M НСК"),
        "now_msk": now_msk.strftime("%d.%m.%Y %H:%M МСК"),
        "urgent": [],
        "act_missing": False,
        "act_cancelled": False,
        "act_note": None,
        "today_due_count": 0,
        "message": None,
    }

    api_key = os.environ.get("OZON_API_KEY")
    if not api_key:
        out["auth_failed"] = True
        out["error"] = "OZON_API_KEY missing"
        out["message"] = "Ключ Ozon перестал работать: в окружении нет OZON_API_KEY."
        print(json.dumps(out, ensure_ascii=False))
        return 2

    try:
        client_id = load_client_id()
    except Exception as e:
        out["error"] = f"cannot read ozon_client_id: {e}"
        out["message"] = "Не удалось прочитать Client-Id магазина Аромагуру, проверку FBS не закончила."
        print(json.dumps(out, ensure_ascii=False))
        return 1

    cutoff_from = now - timedelta(days=60)
    cutoff_to = now + timedelta(days=14)
    unfulfilled_body = {
        "sort_dir": "ASC",
        "limit": 100,
        "filter": {
            "cutoff_from": iso(cutoff_from),
            "cutoff_to": iso(cutoff_to),
            "statuses": ["awaiting_packaging", "awaiting_deliver"],
            "warehouse_ids": [WAREHOUSE_ID],
        },
    }
    st1, data1, unfulfilled, _pages1 = paginate(
        "/v4/posting/fbs/unfulfilled/list", unfulfilled_body, api_key, client_id
    )
    if st1 in (401, 403):
        out["auth_failed"] = True
        out["error"] = f"Ozon API auth failed HTTP {st1}"
        out["message"] = "Ключ Ozon перестал работать (ошибка доступа к Seller API)."
        print(json.dumps(out, ensure_ascii=False))
        return 2
    if st1 >= 400 or st1 == 0:
        out["error"] = f"unfulfilled/list HTTP {st1}: {json.dumps(safe_err(data1), ensure_ascii=False)[:400]}"
        out["message"] = f"Не удалось получить список несобранных FBS-отправлений Аромагуру (HTTP {st1})."
        print(json.dumps(out, ensure_ascii=False))
        return 3

    list_body = {
        "sort_dir": "ASC",
        "limit": 100,
        "filter": {
            "since": iso(now - timedelta(days=14)),
            "to": iso(now + timedelta(days=14)),
            "statuses": ["awaiting_deliver", "awaiting_packaging"],
            "warehouse_id": [WAREHOUSE_ID],
        },
    }
    st2, data2, listed, _pages2 = paginate("/v4/posting/fbs/list", list_body, api_key, client_id)
    if st2 in (401, 403):
        out["auth_failed"] = True
        out["error"] = f"Ozon API auth failed HTTP {st2}"
        out["message"] = "Ключ Ozon перестал работать (ошибка доступа к Seller API)."
        print(json.dumps(out, ensure_ascii=False))
        return 2

    by_num = {}
    for p in unfulfilled + (listed if st2 < 400 else []):
        if p.get("status") in AWAITING and p.get("posting_number"):
            by_num[p.get("posting_number")] = p

    urgent = []
    today_due = []
    for p in by_num.values():
        pickup_dt = parse_dt(p.get("shipment_date_without_delay"))
        deadline_dt = parse_dt(p.get("shipment_date"))
        pickup_date = pickup_dt.astimezone(MSK).date() if pickup_dt else None
        deadline_passed = bool(deadline_dt and deadline_dt <= now)
        pickup_due = bool(pickup_date and pickup_date <= today_msk)
        if not (pickup_due or deadline_passed):
            continue
        item = {
            "posting_number": p.get("posting_number"),
            "status": p.get("status"),
            "status_ru": STATUS_RU.get(p.get("status") or "", p.get("status") or ""),
            "products": products_str(p),
            "recommended_pickup": fmt_both(pickup_dt),
            "assembly_deadline": fmt_both(deadline_dt),
            "pickup_date_msk": str(pickup_date) if pickup_date else None,
            "overdue_pickup": bool(pickup_date and pickup_date < today_msk),
            "deadline_passed": deadline_passed,
            "until_pickup": hours_phrase((pickup_start - now_msk).total_seconds()) if pickup_date == today_msk else (
                hours_phrase((pickup_dt - now).total_seconds()) if pickup_dt else None
            ),
            "until_courier_end": hours_phrase((pickup_end - now_msk).total_seconds()) if pickup_date and pickup_date <= today_msk else None,
        }
        urgent.append(item)
        if pickup_date == today_msk:
            today_due.append(item)

    def sort_key(it):
        return (0 if it["overdue_pickup"] or it["deadline_passed"] else 1, it["posting_number"] or "")
    urgent.sort(key=sort_key)
    out["urgent"] = urgent
    out["today_due_count"] = len(today_due)

    act_from = (today_msk - timedelta(days=2)).isoformat()
    act_to = (today_msk + timedelta(days=1)).isoformat()
    st_act, data_act = api(
        "/v2/posting/fbs/act/list",
        {"filter": {"date_from": act_from, "date_to": act_to}, "limit": 50},
        api_key, client_id,
    )
    today_acts = []
    if st_act in (401, 403):
        out["auth_failed"] = True
        out["error"] = f"Ozon API auth failed HTTP {st_act}"
        out["message"] = "Ключ Ozon перестал работать (ошибка доступа к Seller API)."
        print(json.dumps(out, ensure_ascii=False))
        return 2
    if st_act == 200 and isinstance(data_act, dict):
        acts = data_act.get("result") or data_act.get("acts") or []
        today_acts = [a for a in acts if str(a.get("departure_date") or "")[:10] == str(today_msk)]
    elif st_act >= 400 or st_act == 0:
        out["error"] = f"act/list HTTP {st_act}: {json.dumps(safe_err(data_act), ensure_ascii=False)[:300]}"

    st_c, data_c = api(
        "/v2/carriage/delivery/list",
        {"limit": 50, "filter": {"departure_date": today_msk.isoformat()}},
        api_key, client_id,
    )
    today_carriages = []
    if st_c == 200 and isinstance(data_c, dict):
        for m in data_c.get("methods") or []:
            if m.get("warehouse_id") and m.get("warehouse_id") != WAREHOUSE_ID:
                continue
            if str(m.get("departure_date") or "")[:10] not in ("", str(today_msk)):
                continue
            for c in m.get("carriages") or []:
                today_carriages.append(c)
    elif st_c in (401, 403):
        out["auth_failed"] = True
        out["error"] = f"Ozon API auth failed HTTP {st_c}"
        out["message"] = "Ключ Ozon перестал работать (ошибка доступа к Seller API)."
        print(json.dumps(out, ensure_ascii=False))
        return 2

    live_acts = [a for a in today_acts if str(a.get("status") or "").lower() not in ("cancelled", "canceled")]
    cancelled_acts = [a for a in today_acts if str(a.get("status") or "").lower() in ("cancelled", "canceled")]
    live_carriages = [c for c in today_carriages if str(c.get("status") or "").lower() not in ("cancelled", "canceled")]
    cancelled_carriages = [c for c in today_carriages if str(c.get("status") or "").lower() in ("cancelled", "canceled")]

    has_today_shipments = len(today_due) > 0 or any(it["overdue_pickup"] or it["deadline_passed"] for it in urgent)
    act_missing = has_today_shipments and not live_acts and not live_carriages
    act_cancelled = has_today_shipments and (bool(cancelled_acts) or bool(cancelled_carriages)) and not live_acts and not live_carriages
    out["act_missing"] = act_missing
    out["act_cancelled"] = act_cancelled
    if act_cancelled:
        out["act_note"] = "Отгрузка/акт на сегодня отменён."
    elif act_missing:
        out["act_note"] = "Отгрузки/акта на сегодня нет."
    elif live_acts or live_carriages:
        statuses = [str(a.get("status")) for a in live_acts] + [str(c.get("status")) for c in live_carriages]
        out["act_note"] = "Отгрузка на сегодня создана (статус: " + ", ".join(s for s in statuses if s) + ")."

    out["ok"] = True

    if not urgent and not act_missing and not act_cancelled:
        print(json.dumps({**out, "message": None}, ensure_ascii=False))
        return 0

    n = len(urgent)
    unpacked = sum(1 for it in urgent if it["status"] == "awaiting_packaging")
    waiting_deliver = sum(1 for it in urgent if it["status"] == "awaiting_deliver")
    overdue_n = sum(1 for it in urgent if it["overdue_pickup"] or it["deadline_passed"])

    bits = []
    if n:
        if unpacked and unpacked == n:
            bits.append(f"{n} отправлени{'е' if n == 1 else 'я' if n < 5 else 'й'} ещё не собраны")
        elif waiting_deliver and waiting_deliver == n:
            bits.append(f"{n} отправлени{'е' if n == 1 else 'я' if n < 5 else 'й'} собраны, но не переданы курьеру")
        else:
            parts = []
            if unpacked:
                parts.append(f"{unpacked} не собраны")
            if waiting_deliver:
                parts.append(f"{waiting_deliver} не переданы курьеру")
            bits.append(f"{n} срочных отправлений: " + ", ".join(parts))
        if window == "afternoon":
            bits.append("их нужно собрать и отдать в сегодняшний забор (курьер 13:00–18:00 МСК)")
        else:
            bits.append("должны уехать сегодня, курьер до 18:00 МСК")
    headline = "Срочно: " + (", ".join(bits) if bits else "проблема с сегодняшней отгрузкой")
    extras = []
    if out["act_note"] and (act_missing or act_cancelled):
        extras.append(out["act_note"])
    if has_today_shipments or any(it["pickup_date_msk"] == str(today_msk) for it in urgent):
        if now_msk < cutoff_msk:
            extras.append("До cutoff 12:00 МСК " + hours_phrase((cutoff_msk - now_msk).total_seconds()) + ".")
        extras.append("До конца окна курьера 18:00 МСК " + hours_phrase((pickup_end - now_msk).total_seconds()) + ".")
    if overdue_n:
        extras.append(f"Просроченных по рекомендованному забору: {overdue_n}.")
    lines = [headline + ((". " + " ".join(extras)) if extras else ".")]

    for it in urgent:
        timing = []
        if it["overdue_pickup"]:
            timing.append("рекомендованный забор уже прошёл, " + (it["until_pickup"] or "срок прошёл"))
        elif it["pickup_date_msk"] == str(today_msk):
            timing.append("до начала забора 13:00 МСК " + (it["until_pickup"] or ""))
            if it["until_courier_end"]:
                timing.append("до конца окна " + it["until_courier_end"])
        if it["deadline_passed"]:
            timing.append("дедлайн сборки уже наступил")
        time_bit = "; ".join(t for t in timing if t)
        lines.append(
            f"{it['posting_number']} — {it['products']}. "
            f"{it['status_ru']}. "
            f"Рекомендованный забор {it['recommended_pickup']}, "
            f"дедлайн сборки {it['assembly_deadline']}"
            + (f". {time_bit}." if time_bit else ".")
        )

    out["message"] = "\n".join(lines)
    print(json.dumps(out, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
