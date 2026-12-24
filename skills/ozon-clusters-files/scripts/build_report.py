#!/usr/bin/env python3
"""HTML-отчёт по раскладке кластеров Ozon.

Тянет отправления через cluster_plan.py, считает план и рендерит
самодостаточную HTML-страницу (весь CSS/JS внутри, светлая и тёмная тема,
тултипы). Внешних зависимостей нет.

  export OZON_CLIENT_ID=... OZON_API_KEY=...
  python3 scripts/build_report.py --days 90 --out ozon-clusters.html

Опции:
  --days N        глубина анализа, по умолчанию 90 (меньше 30 брать не стоит)
  --from --to     явный период вместо --days
  --no-recent     не считать контрольный срез за последние 30 дней
  --plan FILE     взять готовый JSON от `cluster_plan.py --json` вместо запроса к API
  --out FILE      куда писать HTML (по умолчанию ozon-clusters.html)

Срок доставки не считается: Ozon не отдаёт дату вручения в /v3/posting/fbo/list.
"""
import argparse, json, os, sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cluster_plan import fetch, fetch_parallel, build_plan  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "report_template.html"

if not TEMPLATE.exists():
    sys.exit(f"Не найден шаблон отчёта: {TEMPLATE}. Скилл установлен не полностью — "
             "нужна папка assets/ рядом со scripts/.")


def to_view(plan, days, recent):
    """Готовит данные под шаблон: спрос, узлы, кривая, матрица источник→кластер."""
    demand, sources = plan["demand"], plan["sources"]

    # матрица «чем возят»: топ-10 источников × топ-10 кластеров доставки
    top_to = [d["cluster"] for d in demand[:10]]
    top_from = [s["cluster"] for s in sources[:10]]
    cell = {}
    for d in demand:
        for s in d["sources"]:
            cell[(s["cluster"], d["cluster"])] = s["orders"]

    return {
        "period": plan["period"],
        "days": days,
        "postings": plan["postings"],
        "localPct": plan["localPct"],
        "postings30": recent["postings"] if recent else None,
        "local30": recent["localPct"] if recent else None,
        "units": sum(d["units"] for d in demand),
        "revenue": sum(d["revenue"] for d in demand),
        "clusters": len(demand),
        "demand": demand,
        "sources": sources,
        "coverage": plan["coverage"],
        "recommended": plan["recommended"],
        "matrix": {
            "from": top_from, "to": top_to,
            "v": [[cell.get((f, t), 0) for t in top_to] for f in top_from],
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--from", dest="d_from")
    ap.add_argument("--to", dest="d_to")
    ap.add_argument("--no-recent", action="store_true")
    ap.add_argument("--plan")
    ap.add_argument("--out", default="ozon-clusters.html")
    ap.add_argument("--rows-cache", help="сохранить/читать сырые отправления (JSON), чтобы не качать заново")
    a = ap.parse_args()

    d_to = a.d_to or date.today().isoformat()
    d_from = a.d_from or (date.today() - timedelta(days=a.days)).isoformat()
    days = (date.fromisoformat(d_to) - date.fromisoformat(d_from)).days or a.days

    recent = None
    if a.plan:
        plan = json.load(open(a.plan, encoding="utf-8"))
        d_from, d_to = plan["period"]["from"], plan["period"]["to"]
        days = (date.fromisoformat(d_to) - date.fromisoformat(d_from)).days or days
    else:
        cid, key = os.environ.get("OZON_CLIENT_ID"), os.environ.get("OZON_API_KEY")
        if not cid or not key:
            sys.exit("Нужны OZON_CLIENT_ID и OZON_API_KEY (ЛК Ozon → Настройки → Seller API)")
        if a.rows_cache and os.path.exists(a.rows_cache):
            rows = json.load(open(a.rows_cache, encoding="utf-8"))
        else:
            rows = fetch_parallel(cid, key, d_from, d_to)
            if a.rows_cache:
                json.dump(rows, open(a.rows_cache, "w", encoding="utf-8"), ensure_ascii=False)
        plan = build_plan(rows, d_from, d_to)
        if not a.no_recent and days > 35:
            r_from = (date.fromisoformat(d_to) - timedelta(days=30)).isoformat()
            # контрольный срез берём из уже скачанных строк (быстрее и без второго обхода API)
            rr = [r for r in rows if (r.get("created") or "")[:10] >= r_from] if rows and rows[0].get("created") else fetch(cid, key, r_from, d_to)
            recent = build_plan(rr, r_from, d_to)
            if not recent.get("postings"):
                recent = None

    if not plan.get("postings"):
        sys.exit(plan.get("note", "За период нет доставленных отправлений FBO — считать не на чем."))

    # plan.json рядом с отчётом (его можно скормить обратно через --plan)
    pj = Path(a.out).with_name("plan.json")
    pj.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")

    html = TEMPLATE.read_text(encoding="utf-8").replace(
        "__DATA__", json.dumps(to_view(plan, days, recent), ensure_ascii=False))
    Path(a.out).write_text(html, encoding="utf-8")
    print(f"{a.out} · {plan['postings']} отправлений · локальность {plan['localPct']}% · "
          f"расчётный набор {len(plan['recommended'])} кластеров · практический {len(plan.get('practical', []))}")


if __name__ == "__main__":
    main()
