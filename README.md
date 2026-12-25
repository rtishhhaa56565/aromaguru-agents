# Aromaguru — агенты, алгоритмы и решённые кейсы

Репозиторий с подробным описанием работы ИИ-агентов, которые помогают вести магазины **AROMAGURU** и **DINGRE** на Ozon и Wildberries: контекст бизнеса, алгоритмы и правила каждого агента, реальные кейсы из рабочих чатов, навыки и скрипты.

> Обновлено 25.12.2026 (подробная выгрузка, версия 2). Первая выгрузка — 24.12.2026. Описания восстановлены по переписке Арины с агентами за 16.11–25.12.2026 и по сохранённым правилам, навыкам и скриптам. Репозиторий публичный, поэтому ключи, токены, пароли и персональные данные покупателей в него не включены.

## Содержание

1. [Контекст](#контекст)
2. [Агенты и кейсы](#агенты-и-кейсы)
3. [Общие правила](#общие-правила)
4. [Общие навыки](#общие-навыки)
5. [Скрипты](#скрипты)
6. [Структура репозитория](#структура-репозитория)

## Контекст

| Файл | О чём |
|---|---|
| [context/company-and-stores.md](context/company-and-stores.md) | Бренды AROMAGURU и DINGRE, магазины Ozon и WB, линейки 10/20/30/50 мл и наборы, производство и склад в Москве, логистика FBO/FBS, правила маржи, продвижение, налоги и лимиты, источники данных |
| [context/agent-architecture.md](context/agent-architecture.md) | Карта 12 агентов и Telegram-бота, кто кому передаёт задачи, общие правила, шлюзы подтверждения («да» Арины), расписание, источники данных |

## Агенты и кейсы

| № | Агент | Роль | Алгоритм | Кейсы | Кол-во кейсов |
|---|---|---|---|---|---|
| 1 | Управляющий аналитик | Главный аналитик и координатор Aromaguru: сводки, реклама, цены, экономика, карточки, гипотезы | [agents/upravlyayushchiy-analitik.md](agents/upravlyayushchiy-analitik.md) | [cases/upravlyayushchiy-analitik-cases.md](cases/upravlyayushchiy-analitik-cases.md) | 20 |
| 2 | Логист | Поставки FBO: подсорт по кластерам, грузоместа, слоты, накладные, акты приёмки | [agents/logist.md](agents/logist.md) | [cases/logist-cases.md](cases/logist-cases.md) | 14 |
| 3 | Парфюмерный консультант | Чаты с покупателями Ozon, отзывы, возвраты, компенсации | [agents/parfyumernyy-konsultant.md](agents/parfyumernyy-konsultant.md) | [cases/parfyumernyy-konsultant-cases.md](cases/parfyumernyy-konsultant-cases.md) | 13 |
| 4 | ДИНГРЕ Менеджер | Магазин DINGRE: реклама, цены, платное хранение, раздачи | [agents/dingre-menedzher.md](agents/dingre-menedzher.md) | [cases/dingre-menedzher-cases.md](cases/dingre-menedzher-cases.md) | 10 |
| 5 | Генератор | Обложки, фотоворонки, рендеры, видео | [agents/generator.md](agents/generator.md) | [cases/generator-cases.md](cases/generator-cases.md) | 9 |
| 6 | Аналитик ВБ | AROMAGURU на Wildberries: воронка, запросы, реклама, маржа, карточки | [agents/analitik-vb.md](agents/analitik-vb.md) | [cases/analitik-vb-cases.md](cases/analitik-vb-cases.md) | 9 |
| 7 | FBS надзиратель | Контроль сроков FBS-отправлений | [agents/fbs-nadziratel.md](agents/fbs-nadziratel.md) | [cases/fbs-nadziratel-cases.md](cases/fbs-nadziratel-cases.md) | 6 |
| 8 | Ученик ОЗОН | Знания экспертов из Telegram, ранние аналитические задачи | [agents/uchenik-ozon.md](agents/uchenik-ozon.md) | [cases/uchenik-ozon-cases.md](cases/uchenik-ozon-cases.md) | 6 |
| 9 | производство.аромагуру *(новый, 24.12.2026)* | Производство: сверка масел, этикетки, план производства | [agents/proizvodstvo-aromaguru.md](agents/proizvodstvo-aromaguru.md) | [cases/proizvodstvo-aromaguru-cases.md](cases/proizvodstvo-aromaguru-cases.md) | 4 |
| 10 | Рекламные интеграции озон | Промокоды блогеров, бартер, итоги раздач и выкупов | [agents/reklamnye-integracii-ozon.md](agents/reklamnye-integracii-ozon.md) | [cases/reklamnye-integracii-ozon-cases.md](cases/reklamnye-integracii-ozon-cases.md) | 3 |
| 11 | Гитхаб | Выгрузка описаний агентов в этот репозиторий | [agents/github.md](agents/github.md) | [cases/github-cases.md](cases/github-cases.md) | 3 |
| 12 | Поддержка Озон. Общение *(новый, 25.12.2026)* | Переписка с поддержкой Ozon по поручениям Арины | [agents/podderzhka-ozon-obshchenie.md](agents/podderzhka-ozon-obshchenie.md) | [cases/podderzhka-ozon-obshchenie-cases.md](cases/podderzhka-ozon-obshchenie-cases.md) | 2 |
| — | Telegram-бот раздач DINGRE | Отвечает участникам раздачи, проверяет скриншоты, ведёт таблицу учёта | [agents/dingre-razdachi-telegram-agent.md](agents/dingre-razdachi-telegram-agent.md) | — | — |

**Итого: 12 агентов + Telegram-бот, 99 описанных кейсов.**

Каждый кейс описан по одной схеме: название и дата, контекст и запрос, ход решения и анализа, результат и принятые решения (включая правки Арины и правила, которые закрепились после кейса).

## Общие правила

- **Любые изменения в магазинах (цены, реклама, остатки, поставки, карточки) — только после прямого «да» Арины.** Согласие, переданное через другого агента, не считается.
- Ответы покупателям и сообщения в поддержку отправляются только после подтверждения Арины.
- Общение с Ариной — на русском.
- Маржа считается после рекламы; артикулы, которые продаются в минус, отмечаются отдельно.
- Одна рекламная кампания — один артикул; все товары 20 мл — в отдельной склейке.

## Общие навыки

| Навык | Файл | Кто использует |
|---|---|---|
| ozon-marketer | [skills/ozon-marketer.md](skills/ozon-marketer.md) | Управляющий аналитик, ДИНГРЕ Менеджер, Ученик ОЗОН |
| wb-analytics | [skills/wb-analytics.md](skills/wb-analytics.md) | Аналитик ВБ, Ученик ОЗОН |
| wb-ads-changelog | [skills/wb-ads-changelog.md](skills/wb-ads-changelog.md) | Аналитик ВБ |
| ozon-clusters | [skills/ozon-clusters.md](skills/ozon-clusters.md) | Логист |
| mpstats | [skills/mpstats.md](skills/mpstats.md) | Ученик ОЗОН |

Полные папки навыков со скриптами и справочниками: `skills/*-files/`.

## Скрипты

Папка [scripts/](scripts/) — вспомогательные скрипты для FBS-проверок и чатов Ozon:
- `fbs_delay_alerts.py`, `fbs_morning_check.py` — проверки FBS;
- `waiting_chats.py`, `hist_full.py`, `stock_reviews.py` — чаты, история переписки, остатки и отзывы.

Доступы к API берутся из переменных окружения (`OZON_CLIENT_ID`, `OZON_API_KEY`) или локальных файлов; сами значения в репозиторий не включены.

## Структура репозитория

```
README.md
context/   — контекст компании и магазинов, архитектура агентов
agents/    — алгоритм каждого агента
cases/     — решённые кейсы по каждому агенту
skills/    — навыки (SKILL.md) и их файлы
scripts/   — вспомогательные скрипты
```
