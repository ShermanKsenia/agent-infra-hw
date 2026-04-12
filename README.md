# Infrastructure track HW

## Минимальный прототип: LLM‑провайдеры, балансировщик и базовый мониторинг

Задачи:
1. Окружение и деплой. Используйте Docker Compose для развёртывания всех компонентов.
2. Сконфигурируйте несколько тестовых LLM‑провайдеров (это могут быть реальные API, например OpenAI и Anthropic, либо локальные мок‑сервисы);
3. Простейший LLM‑балансировщик. Реализуйте прокси, который получает запросы на генерацию и распределяет их между провайдерами по названию моделей, а в случае одинаковых реплик, по круговому алгоритму (round robin) или статическому набору весов.

   *Учитывайте, что LLM‑запросы — дорогой и переменный по длительности ресурс, поэтому балансировщик должен поддерживать поточное чтение и не разрывать соединения. Верните пользователю ответ выбранного провайдера.*

4. Минимальный мониторинг.
   - Интегрируйте OpenTelemetry для логирования входящих запросов и времени ответа. Снимайте метрики: число запросов, средняя/хвостовая латентность (p50/p95), коды ответов и загруженность CPU.
   - Экспортируйте эти метрики в Prometheus и настройте пару простых дашбордов в Grafana (например, графики латентности и распределения трафика по провайдерам).
   - Добавьте health‑check endpoint для каждого сервиса.

---

## Документация

Подробности по проекту собраны в каталоге [`docs/`](docs/):

- [Архитектура](docs/architecture.md) — компоненты, OTLP/Prometheus/Grafana, Mermaid-диаграммы запросов
- [API](docs/api.md) — эндпоинты балансировщика и моков, коды ответов, фактический upstream для внешнего маршрута
- [Развёртывание](docs/deployment.md) — порты, health-check, обновление `routes.yaml`, секреты
- [Отчёт о тестировании](docs/testing-report.md) — уровни тестов, команды воспроизведения
- [Балансировка](docs/load-balancing.md) — smooth weighted round-robin и заметки по метрикам

**Интерактивная спецификация (Swagger UI):** после `docker compose up` откройте у балансировщика `http://localhost:8080/docs` (и `http://localhost:8080/openapi.json`); у мок-провайдеров — `http://localhost:8001/docs` и `http://localhost:8002/docs` (у каждого сервиса также есть `/openapi.json`).

---

## Реализация

### Стек

- Пакет **Python** [`app/`](app/): [`app.balancer`](app/balancer/) (прокси на FastAPI, сглаженный взвешенный round-robin, потоковый `httpx`), [`app.mock_provider`](app/mock_provider/) (эндпоинты в духе OpenAI: `/v1/chat/completions` + SSE + `/health`).
- **Docker Compose**: сервисы `mock-a`, `mock-b`, `balancer`, `otel-collector`, `prometheus`, `grafana`.
- **Маршрутизация**: в [`config/routes.yaml`](config/routes.yaml) задано соответствие **имя модели → список upstream** (`base_url`, `weight`, опционально `use_openai_auth`). У моков есть общий идентификатор модели **`shared-demo`** и уникальные имена на каждый инстанс.
- **Наблюдаемость**: трейсы и метрики OpenTelemetry с балансировщика → OTLP (gRPC) → коллектор → сбор Prometheus → Grafana ([`grafana/provisioning`](grafana/provisioning/)).

### Запуск в Docker

```bash
cp .env.example .env   # по желанию; задайте OPENAI_API_KEY — ключ API OpenRouter для внешнего маршрута (см. routes.yaml)
docker compose up --build
```

- Балансировщик: `http://localhost:8080` (например, `POST /v1/chat/completions`, `GET /health`)
- Моки: `http://localhost:8001`, `http://localhost:8002`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000` (логин по умолчанию `admin` / `admin`)

### Локальная разработка и тесты

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[test]"
pytest tests/
```

### Скрипт проверки (при запущенном Compose)

Скрипт запускается на хосте и требует установленных зависимостей проекта (`httpx` и др.):

```bash
pip install -e .
export BALANCER_BASE_URL=http://localhost:8080
python scripts/smoke_balancer.py
```

По желанию — ноутбук: [`notebooks/smoke_test.ipynb`](notebooks/smoke_test.ipynb).

### Переменные окружения

См. [`.env.example`](.env.example). Важно: для маршрутов к **OpenRouter** (`gpt-4o-mini`, `openai/gpt-4o-mini` в `routes.yaml`) в переменной **`OPENAI_API_KEY`** задаётся ключ с [openrouter.ai](https://openrouter.ai/) (в Compose он уходит в балансировщик как `Authorization: Bearer …`). Не обязателен, если используете только моки.
