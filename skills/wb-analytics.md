---
name: wb-analytics
description: >
  Продажи WB, поисковая аналитика, воронка продаж, остатки на складах, видимость товаров в поиске Wildberries.
  Используй для любых вопросов про аналитику продавца WB: статистика карточек, клики, корзины, заказы, выкупы,
  поисковые запросы, история остатков, CSV-отчёты, избранное (wishlist), метрики WB Club.
  Активируй даже если пользователь не говорит «analytics» напрямую —
  достаточно упоминания продаж, позиций, видимости, воронки или остатков на Wildberries.
---

# WB Analytics Skill

Работа с **Wildberries Analytics API** — полная аналитика продавца.

## Установка

Убедись что `WB_API_KEY` задан в `/root/.openclaw/api-keys.env`.

## Команды

| Команда | Эндпоинт | Описание |
|---------|----------|----------|
| **ВОРОНКА ПРОДАЖ (v3)** | | |
| `funnel-products` | `POST /api/analytics/v3/sales-funnel/products` | Статистика карточек за период (макс 365 дней). Вкл. `addToWishlist`, `wbClub` |
| `funnel-history` | `POST /api/analytics/v3/sales-funnel/products/history` | Статистика по дням (макс 7 дней). Вкл. динамику `addToWishlistDynamic`, `wbClubDynamic` |
| `funnel-grouped` | `POST /api/analytics/v3/sales-funnel/grouped/history` | Статистика групп по дням (макс 7 дней). Вкл. `addToWishlistCount` |
| **ПОИСКОВЫЕ ЗАПРОСЫ (v2)** | | |
| `search-report` | `POST /api/v2/search-report/report` | Основная страница поискового отчёта |
| `search-groups` | `POST /api/v2/search-report/table/groups` | Пагинация по группам |
| `search-details` | `POST /api/v2/search-report/table/details` | Пагинация по товарам в группе |
| `search-texts` | `POST /api/v2/search-report/product/search-texts` | Тексты поисковых запросов (лимит 30-100) |
| `search-orders` | `POST /api/v2/search-report/product/orders` | Заказы по товарам |
| **ИСТОРИЯ ОСТАТКОВ (v2)** | | |
| `stocks-groups` | `POST /api/v2/stocks-report/products/groups` | История остатков по группам |
| `stocks-products` | `POST /api/v2/stocks-report/products/products` | История остатков по товарам |
| `stocks-sizes` | `POST /api/v2/stocks-report/products/sizes` | История остатков по размерам |
| `stocks-offices` | `POST /api/v2/stocks-report/offices` | Список складов |
| **CSV ОТЧЁТЫ (v2)** | | |
| `csv-create` | `POST /api/v2/nm-report/downloads` | Создать CSV отчёт (макс 20/сутки) |
| `csv-list` | `GET /api/v2/nm-report/downloads` | Список отчётов (фильтр --ids=) |
| `csv-retry` | `POST /api/v2/nm-report/downloads/retry` | Повторная генерация |
| `csv-download` | `GET /api/v2/nm-report/downloads/file/{id}` | Скачать отчёт (ZIP, доступен 48ч) |

**Base URL:** `https://seller-analytics-api.wildberries.ru`

## Форматы дат

Разные группы методов используют **разные форматы дат** — это исторически сложившееся различие между v2 и v3 API, и главный источник ошибок 400.

### v3 — Воронка продаж

```json
{"selectedPeriod": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}, "pastPeriod": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}}
```
Используй для: `funnel-products`, `funnel-history`, `funnel-grouped`

### v2 — Поисковые запросы

```json
{"currentPeriod": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}, "pastPeriod": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}}
```
Используй для: `search-report`, `search-groups`, `search-details`, `search-texts`

**Исключение — search-orders:** `{"period": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}}`

### v2 — Остатки

```json
{"currentPeriod": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}}
```
Используй для: `stocks-groups`, `stocks-products`, `stocks-sizes`, `stocks-offices`

### CSV отчёты

```json
{"params": {"startDate": "YYYY-MM-DD", "endDate": "YYYY-MM-DD"}}
```
CSV-отчёты типа SEARCH_QUERIES_PREMIUM_REPORT_TEXT поддерживают дополнительные фильтры в `params`: `subjectIds`, `tagIds`.

## Обязательные поля по методам

| Метод | Обязательные поля |
|-------|-------------------|
| `funnel-products` | `selectedPeriod` |
| `funnel-history` | `selectedPeriod`, `nmIds` (массив) |
| `funnel-grouped` | `selectedPeriod` |
| `search-report` | `currentPeriod`, `positionCluster`, `orderBy`, `limit`, `offset` |
| `search-groups` | `currentPeriod` |
| `search-details` | `currentPeriod`, `nmIds` |
| `search-texts` | `currentPeriod`, `nmId` (одиночный) |
| `search-orders` | `period`, `nmId`, `searchTexts` (массив строк, мин. 1) |
| `stocks-groups` | `currentPeriod`, `availabilityFilters`, `stockType`, `skipDeletedNm`, `orderBy` |
| `stocks-products` | `currentPeriod`, `availabilityFilters`, `stockType`, `skipDeletedNm`, `orderBy` |
| `stocks-sizes` | `currentPeriod`, `availabilityFilters`, `stockType`, `skipDeletedNm`, `orderBy` |
| `stocks-offices` | `currentPeriod`, `stockType` ("mp"\|"wh"), `skipDeletedNm` |
| `csv-create` | `reportType`, `userReportName`, `params` |

## Метрики v3 воронки (новые поля)

Ответы `funnel-products` и `funnel-history` содержат поля, которые важно не потерять при анализе:

- **`addToWishlist`** — сколько раз товар добавили в «Отложенные» (избранное)
- **`wbClub`** — блок метрик программы лояльности WB Club:
  - `orderCount`, `orderSum` — заказы участников WB Club
  - `buyoutCount`, `buyoutSum` — выкупы участников
  - `cancelCount`, `cancelSum` — отмены участников
  - `avgPrice` — средняя цена для участников
  - `buyoutPercent` — процент выкупа участников
  - `avgOrderCountPerDay` — среднее заказов в день от участников
- **`conversions`** — блок конверсий (`addToCartPercent`, `cartToOrderPercent`, `buyoutPercent`)
- **`timeToReady`** — среднее время доставки

Для `funnel-history` аналогичные поля с суффиксом `Dynamic` показывают изменения по дням.

## Rate Limits

- **3 запроса/минуту**, интервал между запросами **20 секунд**
- CSV: максимум **20 заданий/сутки**
- При 429 — жди 60 секунд перед повтором

## Правила батчинга

Группируй `nmIds` (до 1000 в одном запросе):
```bash
# 1 запрос вместо N
echo '{"selectedPeriod":{"start":"2026-02-08","end":"2026-02-15"},"nmIds":[111,222,333]}' | \
  bash skills/wb-analytics/scripts/wb-analytics.sh funnel-products
```

Пагинируй через `limit` + `offset` (интервал 20с между страницами).

Для `funnel-grouped`: произведение фильтров ≤16 (пример: 4 nmIds × 4 subjectIds = 16).

## Лимиты данных

| Параметр | Максимум | Примечание |
|----------|----------|------------|
| `nmIds` | 1000 | Артикулы товаров |
| `subjectIds` | 50 | Предметы/категории |
| `tagIds` | 50 | Теги |
| `brandNames` | 30 | Бренды |
| `limit` (search-texts) | 30 (или 100) | Зависит от тарифа |
| История (products) | 365 дней | `funnel-products` |
| История (history) | 7 дней | `funnel-history`, `funnel-grouped` |

## Примеры

### Воронка продаж за неделю
```bash
echo '{"selectedPeriod":{"start":"2026-02-08","end":"2026-02-15"},"limit":10}' | \
  bash skills/wb-analytics/scripts/wb-analytics.sh funnel-products
```

### История воронки по дням (макс 7 дней)
```bash
echo '{"selectedPeriod":{"start":"2026-02-09","end":"2026-02-15"},"nmIds":[123456,789012]}' | \
  bash skills/wb-analytics/scripts/wb-analytics.sh funnel-history
```

### Поисковые запросы по товару
```bash
echo '{"currentPeriod":{"start":"2026-02-08","end":"2026-02-15"},"nmId":123456,"limit":30}' | \
  bash skills/wb-analytics/scripts/wb-analytics.sh search-texts
```

### Заказы по поисковому запросу
```bash
echo '{"period":{"start":"2026-02-08","end":"2026-02-15"},"nmId":123456,"searchTexts":["keyword"]}' | \
  bash skills/wb-analytics/scripts/wb-analytics.sh search-orders
```

### Остатки на складах
```bash
echo '{"currentPeriod":{"start":"2026-02-01","end":"2026-02-15"},"stockType":"mp","skipDeletedNm":false}' | \
  bash skills/wb-analytics/scripts/wb-analytics.sh stocks-offices
```

### CSV отчёт (создать → проверить → скачать)
```bash
# Создать
echo '{"reportType":"DETAIL_HISTORY_REPORT","userReportName":"Feb 2026","params":{"startDate":"2026-02-01","endDate":"2026-02-15","nmIds":[111,222,333]}}' | \
  bash skills/wb-analytics/scripts/wb-analytics.sh csv-create

# Проверить статус
bash skills/wb-analytics/scripts/wb-analytics.sh csv-list --ids=abc-123-xyz

# Скачать (доступен 48ч)
bash skills/wb-analytics/scripts/wb-analytics.sh csv-download abc-123-xyz report.zip
```

**Типы CSV:** DETAIL_HISTORY_REPORT, GROUPED_HISTORY_REPORT, SEARCH_QUERIES_PREMIUM_REPORT_{GROUP|PRODUCT|TEXT}, STOCK_HISTORY_REPORT_CSV, STOCK_HISTORY_DAILY_CSV

## Типичные ошибки

| Ошибка | Причина | Решение |
|--------|---------|---------|
| **400** | Неправильный формат дат | Проверь секцию «Форматы дат» — каждая группа методов использует свой формат |
| **400** на funnel-history | Отсутствует `nmIds` | Передай массив артикулов |
| **400** на search-orders | Неправильный формат | Используй `period:{start,end}` + `searchTexts:["текст"]` |
| **400** на stocks-products | Отсутствует обязательные поля | Передай `currentPeriod`, `orderBy`, `availabilityFilters`, `stockType`, `skipDeletedNm` |
| **429** | Rate limit | Жди 60с, используй батчинг nmIds |
| **429** на funnel-products | Global limiter WB | Блокировка для seller/токена. Возможно нужна подписка «Джем» |

## When NOT to use

- **Реклама** — используй `wb-promotion` (создание/управление кампаниями) или `wb-promotion-stats` (статистика рекламы)
- **Цены и скидки** — это другой API (prices), не аналитика
- **Контент карточек** (описания, фото, характеристики) — используй `wb-content`
- **Отзывы и вопросы** — используй `wb-feedbacks`

## См. также

- **wb-promotion** — переключайся когда нужно создать/изменить/остановить рекламную кампанию
- **wb-promotion-stats** — переключайся когда нужна статистика по рекламе (расходы, CTR рекламы, ставки)
- **references/testing-status.md** — статус тестирования всех методов и changelog

## Файлы

```
skills/wb-analytics/
├── SKILL.md
├── scripts/
│   └── wb-analytics.sh
└── references/
    ├── api-spec.yaml        # OpenAPI спецификация (5382 строки)
    └── testing-status.md    # Статус тестирования и changelog
```

Когда нужны детальные параметры запроса/ответа (полные схемы, типы полей, описания) — прочитай `references/api-spec.yaml`. Файл большой, поэтому читай с `offset` по нужной секции. Структура:
- Строки 28–700: paths (все эндпоинты с описаниями)
- Строки 700–900: CSV-отчёты (поля и форматы)
- Строки 900–1500: search-report и stocks-report эндпоинты
- Строки 1500–4300: schemas запросов (Request-модели)
- Строки 4300–5382: schemas ответов (Response-модели, вкл. WbClub, Conversions)

**Версия:** 2.2 | **API:** Wildberries Seller Analytics API v2/v3
