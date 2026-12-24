#!/usr/bin/env python3
import os, json, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

CLIENT_ID_PATH = "/home/box/agent-data/romaguru/catalog.json"
WAREHOUSE_ID = 1020005028184400
WAREHOUSE_NAME = "Талалихина"
BASE = "https://api-seller.ozon.ru"
MSK = timezone(timedelta(hours=3))
NSK = timezone(timedelta(hours=7))

def load_client_id():
    # File is large; only need the top-level field.
    with open(CLIENT_ID_PATH, "r", encoding="utf-8") as f:
        chunk = f.read(4096)
    # Parse just the prefix object start
    # Prefer json if the first object keys appear early
    for line in chunk.splitlines():
        if "ozon_client_id" in line:
            # "ozon_client_id": "<OZON_CLIENT_ID>",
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

def fmt_nsk(s):
    dt = parse_dt(s)
    if not dt:
        return None
    return dt.astimezone(NSK).strftime("%d.%m.%Y %H:%M НСК")

def date_msk(s):
    dt = parse_dt(s)
    if not dt:
        return None
    return dt.astimezone(MSK).date()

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

def paginate(path, base_body, api_key, client_id, cursor_key="cursor"):
    postings = []
    cursor = ""
    pages = 0
    last_status = 0
    last_data = None
    while True:
        pages += 1
        body = json.loads(json.dumps(base_body))
        body[cursor_key] = cursor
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

def slim(p):
    dm = p.get("delivery_method") or {}
    tf = p.get("tariffication_fact") or {}
    products = []
    for prod in p.get("products") or []:
        products.append({
            "offer_id": prod.get("offer_id") or prod.get("offerId") or "",
            "quantity": prod.get("quantity") or 0,
        })
    defects = []
    if isinstance(tf, dict) and tf.get("defect_types"):
        defects = list(tf.get("defect_types") or [])
    return {
        "posting_number": p.get("posting_number"),
        "status": p.get("status"),
        "substatus": p.get("substatus"),
        "warehouse": dm.get("warehouse"),
        "warehouse_id": dm.get("warehouse_id"),
        "products": products,
        "recommended_pickup_nsk": fmt_nsk(p.get("shipment_date_without_delay")),
        "assembly_deadline_nsk": fmt_nsk(p.get("shipment_date")),
        "pickup_date_msk": str(date_msk(p.get("shipment_date_without_delay"))) if date_msk(p.get("shipment_date_without_delay")) else None,
        "deadline_date_msk": str(date_msk(p.get("shipment_date"))) if date_msk(p.get("shipment_date")) else None,
        "shipment_date_without_delay": p.get("shipment_date_without_delay"),
        "shipment_date": p.get("shipment_date"),
        "defect_types": defects,
    }

def products_str(products):
    if not products:
        return "товары не указаны"
    return ", ".join(f"{p.get('offer_id') or 'без артикула'} × {p.get('quantity') or 0}" for p in products)

def main():
    now_utc = datetime.now(timezone.utc)
    today_msk = now_utc.astimezone(MSK).date()
    tomorrow_msk = today_msk + timedelta(days=1)
    yesterday_msk = today_msk - timedelta(days=1)
    report = {
        "always_notify": True,
        "generated_at_utc": now_utc.isoformat(),
        "today_msk": str(today_msk),
        "today_nsk": now_utc.astimezone(NSK).strftime("%d.%m.%Y %H:%M НСК"),
        "warehouse": WAREHOUSE_NAME,
        "auth_ok": False,
        "auth_status": None,
        "error": None,
        "in_work": 0,
        "awaiting_packaging": 0,
        "awaiting_deliver": 0,
        "overdue": [],
        "today": [],
        "tomorrow": [],
        "other_in_work": [],
        "yesterday_issues": [],
        "yesterday_note": None,
    }

    api_key = os.environ.get("OZON_API_KEY")
    if not api_key:
        report["error"] = "OZON_API_KEY missing"
        report["auth_status"] = 401
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    try:
        client_id = load_client_id()
    except Exception as e:
        report["error"] = f"cannot read ozon_client_id: {e}"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    cutoff_from = now_utc - timedelta(days=60)
    cutoff_to = now_utc + timedelta(days=14)
    since = now_utc - timedelta(days=60)
    to = now_utc + timedelta(days=14)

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
    st1, data1, unfulfilled, pages1 = paginate(
        "/v4/posting/fbs/unfulfilled/list", unfulfilled_body, api_key, client_id
    )

    if st1 in (401, 403):
        msg = ""
        if isinstance(data1, dict):
            msg = str(data1.get("message") or data1.get("error") or "")
        report["auth_status"] = st1
        report["error"] = f"Ozon API auth failed HTTP {st1}" + (f": {msg}" if msg else "")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    if st1 >= 400 or st1 == 0:
        report["auth_status"] = st1
        report["error"] = f"Ozon unfulfilled/list failed HTTP {st1}: {json.dumps(data1, ensure_ascii=False)[:500] if not isinstance(data1, str) else data1[:500]}"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 3

    list_body = {
        "sort_dir": "ASC",
        "limit": 100,
        "filter": {
            "since": iso(since),
            "to": iso(to),
            "statuses": ["awaiting_deliver", "awaiting_packaging"],
            "warehouse_id": [WAREHOUSE_ID],
        },
    }
    st2, data2, listed, pages2 = paginate(
        "/v4/posting/fbs/list", list_body, api_key, client_id
    )

    if st2 in (401, 403):
        report["auth_status"] = st2
        report["error"] = f"Ozon API auth failed HTTP {st2}"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    # Yesterday / recent postings to detect shipment_delay and missed pickups
    recent_body = {
        "sort_dir": "ASC",
        "limit": 100,
        "filter": {
            "since": iso(now_utc - timedelta(days=3)),
            "to": iso(now_utc + timedelta(days=1)),
            "warehouse_id": [WAREHOUSE_ID],
        },
    }
    st3, data3, recent, pages3 = paginate(
        "/v4/posting/fbs/list", recent_body, api_key, client_id
    )

    report["auth_ok"] = True
    report["auth_status"] = 200
    report["pages"] = {"unfulfilled": pages1, "awaiting_list": pages2, "recent_list": pages3, "recent_list_http": st3}

    by_num = {}
    for p in unfulfilled + listed:
        if p.get("status") in ("awaiting_packaging", "awaiting_deliver"):
            by_num[p.get("posting_number")] = p

    in_work = [slim(p) for p in by_num.values()]
    report["awaiting_packaging"] = sum(1 for p in in_work if p["status"] == "awaiting_packaging")
    report["awaiting_deliver"] = sum(1 for p in in_work if p["status"] == "awaiting_deliver")
    report["in_work"] = len(in_work)

    def card(p):
        return {
            "posting_number": p["posting_number"],
            "status": p["status"],
            "products": products_str(p["products"]),
            "recommended_pickup": p["recommended_pickup_nsk"],
            "assembly_deadline": p["assembly_deadline_nsk"],
        }

    for p in in_work:
        pickup = p["pickup_date_msk"]
        item = card(p)
        if pickup and pickup < str(today_msk):
            report["overdue"].append(item)
        elif pickup == str(today_msk):
            report["today"].append(item)
        elif pickup == str(tomorrow_msk):
            report["tomorrow"].append(item)
        else:
            report["other_in_work"].append(item)

    # Also overdue if assembly deadline already passed and still awaiting packaging
    # (already included if pickup date is past; keep pickup-based classification)

    yesterday_issues = []
    yest_due = []
    if st3 < 400:
        for p in recent:
            s = slim(p)
            if s["pickup_date_msk"] != str(yesterday_msk):
                # shipment_delay recorded on a posting that may have left late yesterday
                if "shipment_delay" in (s.get("defect_types") or []) and s.get("pickup_date_msk") == str(yesterday_msk):
                    pass
                continue
            yest_due.append(s)
            still_waiting = s["status"] in ("awaiting_packaging", "awaiting_deliver")
            has_delay = "shipment_delay" in (s.get("defect_types") or [])
            if still_waiting or has_delay:
                yesterday_issues.append({
                    "posting_number": s["posting_number"],
                    "status": s["status"],
                    "products": products_str(s["products"]),
                    "recommended_pickup": s["recommended_pickup_nsk"],
                    "missed_pickup": still_waiting,
                    "shipment_delay": has_delay,
                })

    # Also catch still-waiting in_work with yesterday/earlier pickup already in overdue;
    # yesterday_issues specifically for yesterday.
    # Include in-work items due yesterday that recent list might have missed
    seen = {i["posting_number"] for i in yesterday_issues}
    for p in in_work:
        if p["pickup_date_msk"] == str(yesterday_msk) and p["posting_number"] not in seen:
            yesterday_issues.append({
                "posting_number": p["posting_number"],
                "status": p["status"],
                "products": products_str(p["products"]),
                "recommended_pickup": p["recommended_pickup_nsk"],
                "missed_pickup": True,
                "shipment_delay": "shipment_delay" in (p.get("defect_types") or []),
            })

    report["yesterday_issues"] = yesterday_issues
    report["yesterday_due_count"] = len(yest_due)
    if yesterday_issues:
        bits = []
        delayed = [i for i in yesterday_issues if i["shipment_delay"]]
        missed = [i for i in yesterday_issues if i["missed_pickup"]]
        if delayed:
            bits.append("дефект shipment_delay: " + ", ".join(i["posting_number"] for i in delayed))
        if missed:
            bits.append("не уехали, хотя должны были: " + ", ".join(i["posting_number"] for i in missed))
        report["yesterday_note"] = "Вчера: " + "; ".join(bits) + "."
    else:
        report["yesterday_note"] = None

    # Human-readable block for the reporting model
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("\n---SUMMARY---")
    print("ALWAYS_NOTIFY=true")
    print("LANGUAGE=ru")
    print(f"CHECKED_AT={report['today_nsk']}")
    if not report["auth_ok"]:
        print("AUTH=FAILED")
        print(report["error"])
        return 2
    print("AUTH=OK")
    print(f"IN_WORK={report['in_work']} packaging={report['awaiting_packaging']} awaiting_deliver={report['awaiting_deliver']}")
    print(f"OVERDUE={len(report['overdue'])} TODAY={len(report['today'])} TOMORROW={len(report['tomorrow'])}")
    def line(label, items):
        print(f"{label}:")
        if not items:
            print("  (нет)")
            return
        for i in items:
            print(f"  {i['posting_number']} [{i['status']}] {i['products']}; забор {i['recommended_pickup']}; дедлайн сборки {i['assembly_deadline']}")
    line("ПРОСРОЧЕННЫЕ", report["overdue"])
    line("СЕГОДНЯ С КУРЬЕРОМ (рекомендованный забор сегодня, слот 13:00–18:00 МСК / 17:00–22:00 НСК, cutoff 12:00 МСК)", report["today"])
    line("ЗАВТРА", report["tomorrow"])
    if report["other_in_work"]:
        line("ПРОЧИЕ В РАБОТЕ", report["other_in_work"])
    if report["yesterday_note"]:
        print("YESTERDAY:", report["yesterday_note"])
    else:
        print("YESTERDAY: без дефекта shipment_delay и без оставшихся невыехавших (не упоминать, если нет проблемы)")
    if report["in_work"] == 0 and not report["overdue"] and not report["today"] and not report["yesterday_issues"]:
        print("TONE: одной строкой — сегодня всё спокойно, в работе 0 отправлений (сборка + ожидание отгрузки).")
    else:
        print("TONE: сначала главное (срочное сегодня / просроченное), затем короткий список. Номера, артикул и кол-во, забор и дедлайн с пометкой НСК. Без ПДн покупателей.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

