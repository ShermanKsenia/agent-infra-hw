# API

Описание HTTP-интерфейсов балансировщика и мок-провайдеров. Фактический upstream для маршрутов `gpt-4o-mini` и `openai/gpt-4o-mini` в `config/routes.yaml` — **[OpenRouter](https://openrouter.ai/)** (`https://openrouter.ai/api/v1`), а не «сырой» OpenAI; авторизация — стандартный заголовок `Authorization: Bearer <ключ>`.

## Базовые URL (локально, Docker Compose)

| Сервис | Базовый URL | Примечание |
|--------|-------------|------------|
| Балансировщик | `http://localhost:8080` | снаружи 8080 → внутри контейнера 8000 |
| Мок A | `http://localhost:8001` | |
| Мок B | `http://localhost:8002` | |

## Эндпоинты балансировщика

| Метод | Путь | Описание |
|-------|------|----------|
| `GET` | `/health` | Health-check: `{"status":"ok","service":"llm-balancer"}` |
| `POST` | `/v1/chat/completions` | Прокси к выбранному upstream в стиле OpenAI |

### Живая спецификация (Swagger / OpenAPI)

FastAPI по умолчанию отдаёт:

- **Swagger UI:** `http://localhost:8080/docs`
- **OpenAPI JSON:** `http://localhost:8080/openapi.json`

Аналогично для моков при локальном запуске: `http://localhost:8001/docs`, `http://localhost:8002/docs` (и соответствующие `/openapi.json`).

## `POST /v1/chat/completions` (балансировщик)

Тело запроса — JSON, совместимый с OpenAI Chat Completions (проксируется на `{base_url}/chat/completions` выбранного backend).

| Поле | Тип | Описание |
|------|-----|----------|
| `model` | string, обязательное | Имя модели; должно совпадать с ключом в `config/routes.yaml` |
| `messages` | array, обязательное при валидном запросе | Список сообщений; иначе 422 |
| `stream` | boolean, опционально | `false` по умолчанию; при `true` — потоковый ответ (SSE), байты пересылаются как есть |

### Заголовки и авторизация

- Для backend с `use_openai_auth: true` в маршрутах: передаётся входящий `Authorization`, иначе при отсутствии — `Bearer` из переменной окружения `OPENAI_API_KEY` на балансировщике. Если ни того ни другого нет — ответ **500** с сообщением о необходимости ключа или заголовка.
- Для остальных backend: если клиент прислал `Authorization`, он пробрасывается upstream.

### Коды ответов и ошибки (балансировщик)

Формат ошибок: JSON вида `{"error": {"message": "...", "type": "invalid_request_error"|"server_error"}}` (для 4xx обычно `invalid_request_error`).

| Код | Условие |
|-----|---------|
| 404 | Неизвестная модель (нет маршрута) |
| 422 | Невалидный JSON, `messages` не список, пустой/отсутствующий `model` |
| 500 | Нет авторизации для маршрута с `use_openai_auth` |
| 502 | Ошибка соединения с upstream (`httpx.RequestError`) |
| 503 | Пустой пул backend (на практике при некорректном конфиге) |
| 504 | Таймаут upstream |

Успешные ответы: статус и тело (или поток) совпадают с ответом upstream; для моков дополнительно может приходить заголовок `x-mock-provider`.

## Эндпоинты мок-провайдера

| Метод | Путь | Описание |
|-------|------|----------|
| `GET` | `/health` | Health-check с полем `provider` |
| `POST` | `/v1/chat/completions` | Упрощённый OpenAI-совместимый ответ или SSE |

Ошибки мока: в том числе 400/404/422 с телом `{"error": {...}}` в духе OpenAI (см. `app/mock_provider/main.py`).

Подробнее о развёртывании и портах — [deployment.md](deployment.md).
