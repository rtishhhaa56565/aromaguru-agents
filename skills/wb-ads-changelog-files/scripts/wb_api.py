#!/usr/bin/env python3
"""
Минимальный клиент WB Promotion API (advert-api.wildberries.ru), stdlib only.

Токен ищется в таком порядке: аргумент --token, переменная WB_TOKEN, WB_API_KEY,
файл work/settings.json (ключ wb_token). Токен никогда не пишется в логи.

Лимиты (персональный токен, июль 2026): count 5/с, adverts 5/с, fullstats 3/мин
(на практике ~1 запрос в 30 с на кабинет), upd 1/с, normquery/stats 10/мин.
При 429 — пауза 60 с и один повтор; лимиты считаются на кабинет, а не на IP,
поэтому параллелить запросы бессмысленно.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HOST = "https://advert-api.wildberries.ru"
UA = "wb-ads-changelog/1.0"


class WBAuthError(RuntimeError):
    pass


def resolve_token(explicit: str | None = None, work_dir: Path | None = None) -> str:
    if explicit:
        return explicit.strip()
    for var in ("WB_TOKEN", "WB_API_KEY"):
        v = os.environ.get(var)
        if v:
            return v.strip()
    if work_dir:
        p = Path(work_dir) / "settings.json"
        if p.exists():
            try:
                v = json.loads(p.read_text()).get("wb_token")
                if v:
                    return v.strip()
            except Exception:
                pass
    raise WBAuthError("Нет WB JWT: передай --token, WB_TOKEN или work/settings.json{wb_token}")


class Client:
    def __init__(self, token: str, timeout: int = 60, verbose: bool = True):
        self.token = token
        self.timeout = timeout
        self.verbose = verbose
        self._last_call: dict[str, float] = {}

    def log(self, msg: str) -> None:
        if self.verbose:
            print(msg, file=sys.stderr, flush=True)

    def _throttle(self, key: str, min_interval: float) -> None:
        last = self._last_call.get(key)
        if last is not None:
            wait = min_interval - (time.time() - last)
            if wait > 0:
                self.log(f"  ждём {wait:.0f} с (лимит {key})")
                time.sleep(wait)
        self._last_call[key] = time.time()

    def request(self, method: str, path: str, params: dict | None = None,
                body: Any = None, min_interval: float = 0.25, retries: int = 2) -> Any:
        url = HOST + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Authorization": self.token, "User-Agent": UA, "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        self._throttle(path, min_interval)
        for attempt in range(retries + 1):
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read()
                    if resp.status == 204 or not raw:
                        return None
                    return json.loads(raw)
            except urllib.error.HTTPError as e:
                text = e.read().decode(errors="replace")[:300]
                if e.code in (401, 403):
                    raise WBAuthError(f"{e.code} на {path}: токен без доступа к Продвижению или просрочен")
                if e.code == 429 and attempt < retries:
                    self.log(f"  429 на {path} — пауза 60 с")
                    time.sleep(60)
                    continue
                if e.code >= 500 and attempt < retries:
                    time.sleep(3 * (attempt + 1))
                    continue
                raise RuntimeError(f"HTTP {e.code} на {path}: {text}")
            except urllib.error.URLError as e:
                if attempt < retries:
                    time.sleep(3)
                    continue
                raise RuntimeError(f"Сеть: {e}")
        return None

    # ---- обёртки над методами -------------------------------------------------

    def promotion_count(self) -> dict:
        """GET /adv/v1/promotion/count → {adverts:[{type,status,count,advert_list:[{advertId,changeTime}]}]}"""
        return self.request("GET", "/adv/v1/promotion/count") or {"adverts": []}

    def adverts(self, ids: list[int]) -> list[dict]:
        """GET /api/advert/v2/adverts?ids=… (батчи по 50). Поле type здесь не отдаётся."""
        out: list[dict] = []
        for i in range(0, len(ids), 50):
            batch = ids[i:i + 50]
            payload = self.request("GET", "/api/advert/v2/adverts",
                                   params={"ids": ",".join(map(str, batch))}, min_interval=0.3)
            if isinstance(payload, dict):
                out.extend(payload.get("adverts") or [])
            elif isinstance(payload, list):
                out.extend(payload)
        return out

    def fullstats(self, ids: list[int], begin: str, end: str) -> list[dict]:
        """GET /adv/v3/fullstats?ids=…&beginDate=&endDate= — до 50 ID, окно ≤ 31 день.
        Расход за текущий день здесь всегда 0 — сегодняшний расход берём из upd()."""
        out: list[dict] = []
        for i in range(0, len(ids), 50):
            batch = ids[i:i + 50]
            payload = self.request("GET", "/adv/v3/fullstats",
                                   params={"ids": ",".join(map(str, batch)),
                                           "beginDate": begin, "endDate": end},
                                   min_interval=25)
            if isinstance(payload, list):
                out.extend(payload)
        return out

    def upd(self, begin: str, end: str) -> list[dict]:
        """GET /adv/v1/upd?from=&to= — списания по РК: updTime, updSum, advertId, paymentType."""
        payload = self.request("GET", "/adv/v1/upd", params={"from": begin, "to": end}, min_interval=1)
        return payload if isinstance(payload, list) else []

    def normquery_stats(self, items: list[dict], begin: str, end: str) -> dict | None:
        """POST /adv/v0/normquery/stats body {from,to,items:[{advert_id,nm_id}]} (≤100 items, 10/мин).
        Ответ по кластерам: views, clicks, ctr, cpc, sum, orders?, atbs? — состав меняется, парсим мягко."""
        body = {"from": begin, "to": end, "items": items[:100]}
        return self.request("POST", "/adv/v0/normquery/stats", body=body, min_interval=6.5)


STATUS_RU = {-1: "удалена", 4: "готова к запуску", 7: "завершена", 8: "отменена",
             9: "активна", 11: "на паузе"}
TYPE_RU = {8: "единая ставка (устар.)", 9: "аукцион"}


if __name__ == "__main__":
    # быстрый smoke: python wb_api.py --token XXX
    tok = resolve_token(sys.argv[sys.argv.index("--token") + 1] if "--token" in sys.argv else None,
                        Path("work"))
    c = Client(tok)
    cnt = c.promotion_count()
    print(json.dumps({"buckets": len(cnt.get("adverts") or []), "all": cnt.get("all")}, ensure_ascii=False))
