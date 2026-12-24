#!/usr/bin/env python3
"""
Нормализует «Историю изменений» кампаний WB в единый список событий.

Вход (любая комбинация):
  work/history/*.json  — результат window.wbHistory() из браузера ({card, header, rows})
  work/history/*.xlsx  — файлы «Скачать историю изменений», скачанные руками из ЛК
                          (лист «Кампания» + лист «История изменений»)

Выход: work/history.json
  {"cards": {advert_id: {...карточка РК из листа «Кампания»...}},
   "events": [ {advert_id, nm_id, what, cluster, change, before, after, source, actor,
                ts, date, hour, category, placement, before_num, after_num, delta, pct} ]}

Категории событий (category):
  bid_nm        — ставка на товар (what: «Ставка в поиске» / «Ставка в рекомендациях» / «-» у единой)
  bid_cluster   — ставка на поисковый кластер (what: «Изменилась ставка на кластер», cluster = фраза)
  status        — статус кампании (Активна / Приостановлена / Завершена …)
  placement     — зона показов вкл/выкл (what: «Поиск» / «Рекомендации», change «Изменился статус»)
  autotopup     — настройки автопополнения
  nms           — список товаров в РК
  minus         — минус-фразы / исключения (по ключевым словам; формат WB не подтверждён)
  other         — всё остальное

actor: manager (Источник = «Личный кабинет»), api («Публичное API»), иначе — как есть.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

COL_TS_RE = re.compile(r"дата и время", re.I)


def to_num(v) -> float | None:
    if v is None:
        return None
    s = str(v).strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not s or s in ("-", "[]"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def categorize(what: str, change: str, cluster: str) -> tuple[str, str | None]:
    w = (what or "").strip().lower()
    ch = (change or "").strip().lower()
    cl = (cluster or "").strip()
    if "кластер" in w or (cl and cl != "-" and "ставк" in ch):
        return "bid_cluster", None
    if "минус" in w or "исключ" in w or "минус" in ch:
        return "minus", None
    if "статус кампании" in w or "статус кампании" in ch:
        return "status", None
    if w.startswith("автопополнение"):
        return "autotopup", None
    if w == "товар" or "список товаров" in ch:
        return "nms", None
    if w in ("поиск", "рекомендации", "полки") and "статус" in ch:
        return "placement", w
    if "ставк" in w or "ставк" in ch:
        pl = None
        if "поиск" in w:
            pl = "search"
        elif "рекоменд" in w or "полк" in w:
            pl = "recommendations"
        elif w in ("-", ""):
            pl = "unified"
        return "bid_nm", pl
    return "other", None


def normalize_rows(advert_id: int, rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        keys = {k.strip().lower(): k for k in r}
        def g(*names):
            for n in names:
                for lk, k in keys.items():
                    if lk.startswith(n):
                        return r[k]
            return ""
        ts = str(g("дата и время") or "")
        what = str(g("что изменилось") or "").strip()
        change = str(g("изменение") or "").strip()
        cluster = str(g("кластер") or "").strip()
        before, after = str(g("было") or "").strip(), str(g("стало") or "").strip()
        source = str(g("источник") or "").strip()
        nm = str(g("id товара") or "").strip()
        cat, placement = categorize(what, change, cluster)
        b, a = to_num(before), to_num(after)
        delta = (a - b) if (a is not None and b is not None) else None
        pct = round(delta / b * 100, 1) if (delta is not None and b) else None
        actor = "manager" if "кабинет" in source.lower() else ("api" if "api" in source.lower() else (source or "?"))
        out.append({
            "advert_id": advert_id, "nm_id": int(nm) if nm.isdigit() else None,
            "what": what, "cluster": cluster if cluster and cluster != "-" else None,
            "change": change, "before": before, "after": after, "source": source, "actor": actor,
            "ts": ts, "date": ts[:10], "hour": int(ts[11:13]) if len(ts) >= 13 and ts[11:13].isdigit() else None,
            "category": cat, "placement": placement,
            "before_num": b, "after_num": a, "delta": delta, "pct": pct,
        })
    return out


def read_json(p: Path) -> tuple[int | None, dict, list[dict]]:
    d = json.loads(p.read_text())
    card = d.get("card") or {}
    rows = d.get("rows") or []
    aid = card.get("ID") or (rows[0].get("ID кампании") if rows else None)
    m = re.search(r"\d+", str(aid or ""))
    return (int(m.group()) if m else None), card, rows


def read_xlsx(p: Path) -> tuple[int | None, dict, list[dict]]:
    try:
        import openpyxl  # type: ignore
    except ImportError:
        sys.exit("pip install openpyxl --break-system-packages")
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    card: dict = {}
    rows: list[dict] = []
    for ws in wb.worksheets:
        data = [[("" if c is None else str(c)) for c in r] for r in ws.iter_rows(values_only=True)]
        if not data:
            continue
        header = next((r for r in data if any(COL_TS_RE.search(c) for c in r)), None)
        if header:
            hi = data.index(header)
            for r in data[hi + 1:]:
                if any(r):
                    rows.append({header[i]: (r[i] if i < len(r) else "") for i in range(len(header))})
        else:
            for r in data:
                cells = [c for c in r if c]
                if len(cells) >= 2:
                    card[cells[0]] = cells[1]
                elif len(cells) == 1:
                    card[cells[0]] = ""
    aid = card.get("ID") or (rows[0].get("ID кампании") if rows else None)
    m = re.search(r"\d+", str(aid or ""))
    return (int(m.group()) if m else None), card, rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--since", help="YYYY-MM-DD, отбросить события раньше")
    ap.add_argument("--until", help="YYYY-MM-DD, отбросить события позже")
    args = ap.parse_args()
    work = Path(args.work)
    src = work / "history"
    files = sorted(list(src.glob("*.json")) + list(src.glob("*.xlsx")))
    if not files:
        sys.exit(f"Нет файлов в {src}/ (ожидаю *.json из браузера или *.xlsx из ЛК)")
    cards: dict[str, dict] = {}
    events: list[dict] = []
    seen = set()
    for f in files:
        aid, card, rows = (read_json if f.suffix == ".json" else read_xlsx)(f)
        if aid is None:
            print(f"  {f.name}: не нашёл ID кампании — пропускаю", file=sys.stderr)
            continue
        cards[str(aid)] = card
        for e in normalize_rows(aid, rows):
            key = (e["advert_id"], e["nm_id"], e["what"], e["cluster"], e["before"], e["after"], e["ts"])
            if key in seen:
                continue  # один и тот же файл скачан дважды
            seen.add(key)
            if args.since and e["date"] < args.since:
                continue
            if args.until and e["date"] > args.until:
                continue
            events.append(e)
    events.sort(key=lambda e: (e["ts"], e["advert_id"]))
    # Проверка качества данных: подпись «Увеличилась/Уменьшилась» против чисел «Было → Стало».
    # Верим числам; расхождения считаем, чтобы отчёт честно предупредил.
    mismatch = sum(1 for e in events if e["delta"] is not None and (
        ("увелич" in e["change"].lower() and e["delta"] < 0) or ("уменьш" in e["change"].lower() and e["delta"] > 0)))
    (work / "history.json").write_text(json.dumps({"cards": cards, "events": events, "label_mismatch": mismatch},
                                                  ensure_ascii=False, indent=1))
    by_actor: dict[str, int] = {}
    for e in events:
        by_actor[e["actor"]] = by_actor.get(e["actor"], 0) + 1
    print(json.dumps({"files": len(files), "campaigns": len(cards), "events": len(events),
                      "by_actor": by_actor, "label_mismatch": mismatch,
                      "campaign_ids": sorted(int(k) for k in cards)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
