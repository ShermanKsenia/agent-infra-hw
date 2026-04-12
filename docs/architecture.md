# Архитектура

Краткий обзор компонентов и потоков данных: запросы к LLM, телеметрия и мониторинг.

## Диаграмма компонентов

```mermaid
flowchart LR
  Client[Клиент]
  Balancer[balancer\nFastAPI + httpx]
  MockA[mock-a\n:8001]
  MockB[mock-b\n:8002]
  OpenRouter[OpenRouter API\nHTTPS]
  OTel[otel-collector\nOTLP :4317]
  Prom[Prometheus\n:9090]
  Graf[Grafana\n:3000]

  Client -->|HTTP POST /v1/chat/completions| Balancer
  Balancer -->|маршрут по model| MockA
  Balancer --> MockB
  Balancer --> OpenRouter
  Balancer -->|OTLP gRPC метрики и трейсы| OTel
  OTel -->|scrape :8889| Prom
  Prom --> Graf
```

- **Балансировщик** читает маршруты из `config/routes.yaml` (в Compose каталог `./config` смонтирован в контейнер только для чтения).
- **Мок-провайдеры** — два экземпляра одного приложения с разными портами и наборами моделей.
- **OpenTelemetry Collector** принимает OTLP по gRPC на порту **4317** и экспортирует метрики в формате Prometheus на **8889** (см. `otel-collector-config.yaml`).
- **Prometheus** скрейпит коллектор (см. `prometheus.yml`); **Grafana** использует провижининг из `grafana/provisioning/`.

## Последовательность: нестриминговый запрос

```mermaid
sequenceDiagram
  participant C as Клиент
  participant B as Balancer
  participant U as Upstream

  C->>B: POST /v1/chat/completions (JSON, stream=false)
  B->>B: parse JSON, выбор backend (WRR)
  B->>U: POST .../chat/completions (тело как есть)
  U-->>B: ответ (JSON + заголовки)
  B-->>C: проксированный статус и тело
```

## Последовательность: стриминг (SSE)

```mermaid
sequenceDiagram
  participant C as Клиент
  participant B as Balancer
  participant U as Upstream

  C->>B: POST /v1/chat/completions (stream=true)
  B->>B: выбор backend
  B->>U: stream POST .../chat/completions
  U-->>B: открытый поток (text/event-stream)
  loop chunks
    B-->>C: пересылка байтовых чанков
  end
```

Балансировщик использует `httpx` с потоковым чтением (`stream` + `aiter_bytes()`), чтобы не буферизовать весь ответ и не обрывать долгие соединения.

## Связанные файлы в репозитории

| Область | Пути |
|--------|------|
| Приложение | `app/balancer/` (`main.py`, `routing.py`, `otel_setup.py`, `metrics_extra.py`, `settings.py`), `app/mock_provider/` |
| Конфигурация | `config/routes.yaml`, `docker-compose.yml`, `Dockerfile`, `.env.example` |
| Наблюдаемость | `otel-collector-config.yaml`, `prometheus.yml`, `grafana/provisioning/` |

Для отчёта в PDF диаграммы можно экспортировать из GitHub/IDE или сделать скриншот; исходник остаётся в Mermaid в этом файле.
