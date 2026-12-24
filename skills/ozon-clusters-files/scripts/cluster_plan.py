#!/usr/bin/env python3
"""Подбор кластеров Ozon по фактическим отправлениям FBO.

Чистая математика, без LLM. Тянет /v3/posting/fbo/list и считает:
спрос по кластерам доставки, чем в них возят, узлы отгрузки, локальность
и кривую «сколько складов брать».

  export OZON_CLIENT_ID=... OZON_API_KEY=...
  python3 cluster_plan.py --days 30
  python3 cluster_plan.py --from 2026-07-01 --to 2026-07-31 --json

Срок доставки НЕ считается: Ozon не отдаёт дату вручения в этом эндпоинте.
"""
import argparse, http.client, json, os, sys, time, urllib.error, urllib.request
from collections import defaultdict
from datetime import date, timedelta

API = "https://api-seller.ozon.ru/v3/posting/fbo/list"
PAGE = 100             # потолок страницы у v3 — 100 строк, не 1000
MAX_PAGES = 3000       # потолок 300 тыс. отправлений за прогон (раньше 200 стр. = 20 тыс. молча обрезали период)
MIN_GAIN_PP = 2.0       # прирост меньше 2 п.п. — склад не окупает поставку


def money(v) -> float:
    """Цена в products[].price: раньше число, теперь объект {amount: "1299", currency: "RUB"}.
    Принимаем число, строку и dict (amount/value/price), иначе 0."""
    if isinstance(v, dict):
        for k in ("amount", "value", "price"):
            if v.get(k) not in (None, ""):
                return money(v[k])
        return 0.0
    try:
        return float(str(v).replace(",", ".").replace(" ", "")) if v not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def qty(x) -> int:
    try:
        return int(x.get("quantity") or 0)
    except (TypeError, ValueError):
        return 0


def fetch(client_id: str, api_key: str, d_from: str, d_to: str) -> list[dict]:
    """Постранично забирает отправления. Кластеры лежат в financial_data.

    v3 листает КУРСОРОМ, а не offset: в первый запрос курсор не шлём вовсе,
    дальше берём его из ответа. Сортировка называется sort_dir (в v2 было dir).
    """
    rows: list[dict] = []
    cursor = ""
    seen: set = set()
    for _page in range(MAX_PAGES):
        body = {
            "sort_dir": "ASC",
            "filter": {"since": f"{d_from}T00:00:00.000Z", "to": f"{d_to}T23:59:59.999Z"},
            "limit": PAGE,
            "with": {"analytics_data": True, "financial_data": True},
        }
        if cursor:
            body["cursor"] = cursor
        req = urllib.request.Request(API, data=json.dumps(body).encode(), headers={
            "Client-Id": client_id, "Api-Key": api_key, "Content-Type": "application/json"})
        data = None
        for attempt in range(6):    # ретраи: обрыв чтения, таймаут, 429/5xx — Ozon на длинных выборках это отдаёт регулярно
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.loads(r.read())
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < 5:
                    time.sleep(2 * (attempt + 1)); continue
                sys.exit(f"Ozon API {e.code}: {e.read()[:300].decode(errors='replace')}")
            except (http.client.HTTPException, urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as e:
                if attempt < 5:
                    time.sleep(2 * (attempt + 1)); continue
                sys.exit(f"Ozon API: сеть/чтение не удалось после 6 попыток: {type(e).__name__}")
        if _page % 50 == 0:
            print(f"  стр. {_page}, отправлений {len(rows)}", file=sys.stderr, flush=True)

        # Ozon за год трижды двигал форму ответа: список приходил и в result,
        # и в result.postings, и в postings. Читаем все три, чтобы скилл
        # не разваливался от следующей косметической правки контракта.
        root = data if isinstance(data, dict) else {}
        nested = root.get("result") if isinstance(root.get("result"), dict) else {}
        batch = (root.get("postings") if isinstance(root.get("postings"), list)
                 else root.get("result") if isinstance(root.get("result"), list)
                 else nested.get("postings") if isinstance(nested.get("postings"), list)
                 else [])
        has_next = root.get("has_next", nested.get("has_next"))
        next_cursor = root.get("cursor") or nested.get("cursor") or ""

        for p in batch:
            pn = p.get("posting_number")
            if pn in seen:          # защита от дублей на стыке страниц
                continue
            seen.add(pn)
            fin = p.get("financial_data") or {}
            an = p.get("analytics_data") or {}
            products = p.get("products") or []
            rows.append({
                "status": str(p.get("status") or ""),
                # ВАЖНО: кластеры именно здесь, в analytics_data их нет
                "from": (fin.get("cluster_from") or "").strip(),
                "to": (fin.get("cluster_to") or "").strip(),
                "warehouse": an.get("warehouse_name") or "",
                "created": p.get("created_at") or "",
                "units": sum(qty(x) for x in products),
                "revenue": sum(money(x.get("price")) * qty(x) for x in products),
                # состав отправления: артикул × штуки (для спроса по артикулам в кластере)
                "items": [(str(x.get("offer_id") or ""), qty(x)) for x in products],
            })

        if has_next is False:
            break
        if _page == MAX_PAGES - 1:
            print(f"ВНИМАНИЕ: достигнут потолок {MAX_PAGES} страниц, период обрезан", file=sys.stderr)
        if not next_cursor or next_cursor == cursor:
            break
        if has_next is None and len(batch) < PAGE:
            break
        cursor = next_cursor
    return rows


def fetch_parallel(client_id: str, api_key: str, d_from: str, d_to: str, workers: int = 6) -> list[dict]:
    """Тот же fetch, но по суткам в несколько потоков: курсор последовательный, зато окна независимы.
    На 90 днях и ~40 тыс. отправлений последовательный обход занимает больше часа (3–12 с на страницу)."""
    from concurrent.futures import ThreadPoolExecutor
    d0, d1 = date.fromisoformat(d_from), date.fromisoformat(d_to)
    days = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    done = [0]
    def one(day):
        r = fetch(client_id, api_key, day, day)
        done[0] += 1
        if done[0] % 10 == 0:
            print(f"  суток обработано {done[0]}/{len(days)}", file=sys.stderr, flush=True)
        return r
    out, seen = [], set()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for part in ex.map(one, days):
            out.extend(part)
    return out


def build_plan(rows: list[dict], d_from: str, d_to: str) -> dict:
    live = [r for r in rows if "cancel" not in r["status"].lower() and r["to"]]
    total = len(live)
    if not total:
        return {"postings": 0, "note": "За период нет доставленных отправлений FBO — считать не на чем."}

    # спрос по кластерам доставки + чем в них возят
    by_to: dict = defaultdict(lambda: {"orders": 0, "units": 0, "revenue": 0.0, "from": defaultdict(int)})
    for r in live:
        d = by_to[r["to"]]
        d["orders"] += 1; d["units"] += r["units"]; d["revenue"] += r["revenue"]
        if r["from"]:
            d["from"][r["from"]] += 1
    demand = []
    for cluster, v in by_to.items():
        with_src = sum(v["from"].values())
        demand.append({
            "cluster": cluster, "orders": v["orders"], "units": v["units"],
            "revenue": round(v["revenue"]),
            "share": round(v["orders"] / total * 100, 2),
            "localShare": round(v["from"].get(cluster, 0) / with_src * 100, 1) if with_src else None,
            "sources": sorted(
                ({"cluster": c, "orders": n, "share": round(n / with_src * 100, 1)} for c, n in v["from"].items()),
                key=lambda x: -x["orders"]),
        })
    demand.sort(key=lambda x: -x["orders"])

    # узлы отгрузки: кто чьи заказы забирает
    by_from: dict = defaultdict(lambda: {"orders": 0, "local": 0, "reach": set(), "wh": set()})
    for r in live:
        if not r["from"]:
            continue
        s = by_from[r["from"]]
        s["orders"] += 1
        if r["from"] == r["to"]:
            s["local"] += 1
        s["reach"].add(r["to"])
        if r["warehouse"]:
            s["wh"].add(r["warehouse"])
    with_from = sum(v["orders"] for v in by_from.values()) or 1
    sources = sorted(({
        "cluster": c, "orders": v["orders"],
        "share": round(v["orders"] / with_from * 100, 2),
        "localOrders": v["local"],
        "localOfSelf": round(v["local"] / v["orders"] * 100, 1),
        "reach": len(v["reach"]), "warehouses": sorted(v["wh"]),
    } for c, v in by_from.items()), key=lambda x: -x["orders"])

    # кривая «сколько складов брать»: жадный набор по спросу
    coverage, chosen, covered = [], [], 0
    for d in demand[:15]:
        before = round(covered / total * 100, 1)
        covered += d["orders"]
        after = round(covered / total * 100, 1)
        chosen.append(d["cluster"])
        coverage.append({"count": len(chosen), "added": d["cluster"],
                         "localPct": after, "gain": round(after - before, 1)})

    recommended: list[str] = []
    for step in coverage:
        if recommended and step["gain"] < MIN_GAIN_PP:
            break
        recommended.append(step["added"])

    # проверка на объём (шаг 5 скилла): заказов/день по кластерам расчётного набора
    days = max((date.fromisoformat(d_to) - date.fromisoformat(d_from)).days, 1)
    per_day = {d["cluster"]: d["orders"] / days for d in demand}
    volume = [{"cluster": c, "ordersPerDay": round(per_day[c], 2),
               "verdict": "везти" if per_day[c] >= 1 else "малой партией" if per_day[c] >= 0.5 else "не везти"}
              for c in recommended]
    practical = [v["cluster"] for v in volume if v["ordersPerDay"] >= 0.5]
    if len(practical) < 2:
        practical = recommended[:2]
    cov_by = {c["count"]: c["localPct"] for c in coverage}
    local_now = sum(1 for r in live if r["from"] and r["from"] == r["to"])
    return {
        "postings": total, "period": {"from": d_from, "to": d_to},
        "localPct": round(local_now / total * 100, 1),
        "demand": demand, "sources": sources,
        "coverage": coverage, "recommended": recommended,
        "days": days, "volume": volume, "practical": practical,
        "coverageRecommended": cov_by.get(len(recommended)), "coveragePractical": cov_by.get(len(practical)),
        "note": ("Ozon не отдаёт дату вручения в /v3/posting/fbo/list, поэтому средний срок "
                 "доставки не считается. Отменённые отправления исключены."),
    }


def render(plan: dict) -> str:
    if not plan.get("postings"):
        return plan.get("note", "нет данных")
    L = [f"Отправлений в расчёте: {plan['postings']} за {plan['period']['from']} — {plan['period']['to']}",
         f"Локальность кабинета: {plan['localPct']}%", "",
         "ТОП КЛАСТЕРОВ СПРОСА",
         f"{'кластер':<28}{'заказов':>9}{'доля':>8}{'локально':>10}  основной источник"]
    for d in plan["demand"][:10]:
        src = d["sources"][0]["cluster"] if d["sources"] else "—"
        loc = f"{d['localShare']}%" if d["localShare"] is not None else "—"
        L.append(f"{d['cluster'][:27]:<28}{d['orders']:>9}{d['share']:>7}%{loc:>10}  {src[:24]}")
    L += ["", "СКОЛЬКО СКЛАДОВ БРАТЬ", f"{'складов':<9}{'добавили':<28}{'покрытие':>10}{'прирост':>9}"]
    for s in plan["coverage"]:
        L.append(f"{s['count']:<9}{s['added'][:27]:<28}{s['localPct']:>9}%{s['gain']:>8} п.п.")
    L += ["", f"РЕКОМЕНДАЦИЯ: {len(plan['recommended'])} кластеров — {', '.join(plan['recommended'])}",
          "", plan["note"]]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--from", dest="d_from")
    ap.add_argument("--to", dest="d_to")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    cid, key = os.environ.get("OZON_CLIENT_ID"), os.environ.get("OZON_API_KEY")
    if not cid or not key:
        sys.exit("Нужны OZON_CLIENT_ID и OZON_API_KEY (ЛК Ozon → Настройки → Seller API)")
    d_to = a.d_to or date.today().isoformat()
    d_from = a.d_from or (date.today() - timedelta(days=a.days)).isoformat()
    plan = build_plan(fetch(cid, key, d_from, d_to), d_from, d_to)
    print(json.dumps(plan, ensure_ascii=False, indent=2) if a.json else render(plan))


if __name__ == "__main__":
    main()
