# Отчёт о тестировании

## Уровни и назначение

В каталоге `tests/` используются маркеры из `pyproject.toml`: `unit`, `integration`, `contract`, `observability`.

| Уровень | Файлы | Что проверяют |
|---------|--------|----------------|
| **unit** | `tests/unit/test_routing.py` | Загрузка маршрутов из dict/YAML-структуры, smooth WRR, неизвестная модель, равные веса vs взвешенное распределение |
| **integration** | `tests/integration/test_proxy.py` | Прокси JSON и стриминга через `respx`, 502 от upstream, проброс `Authorization` и OpenAI-auth |
| **contract** | `tests/contract/test_api.py` | Контракт API балансировщика: валидация тела, коды 422/404, форма успешного ответа |
| **observability** | `tests/observability/test_health_metrics.py` | `/health` мока и балансировщика, запись метрик после запроса |

Общие фикстуры: `tests/conftest.py` (тестовый `ModelRouter`, ASGI-клиент балансировщика без OTLP к коллектору).

## Как воспроизвести

```bash
python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[test]"
pytest tests/ -v
```

Опционально (если добавить `pytest-cov` в optional-deps):

```bash
pytest tests/ --cov=app --cov-report=term
```

HTML-отчёт (плагин `pytest-html` входит в extra `[test]`):

```bash
pytest tests/ --html=report.html --self-contained-html
```

Артефакты HTML/JUnit в репозитории не хранятся; актуальный вывод получают командами выше. CI в репозитории на момент написания отсутствует — при сдаче можно приложить сокращённый лог `pytest` или сгенерированный отчёт.

## Пример вывода (локальный прогон)

```
============================= test session starts ==============================
collected 19 items

tests/contract/test_api.py::test_requires_messages_list PASSED
tests/contract/test_api.py::test_invalid_json_body PASSED
tests/contract/test_api.py::test_missing_model PASSED
tests/contract/test_api.py::test_unknown_model_route PASSED
tests/contract/test_api.py::test_non_stream_success_shape PASSED
tests/integration/test_proxy.py::test_non_streaming_proxy_json PASSED
tests/integration/test_proxy.py::test_streaming_proxy_multiple_chunks PASSED
tests/integration/test_proxy.py::test_upstream_502_passthrough PASSED
tests/integration/test_proxy.py::test_openai_auth_header_forwarded PASSED
tests/integration/test_proxy.py::test_client_authorization_forwarded_to_mock_upstream PASSED
tests/observability/test_health_metrics.py::test_mock_provider_health PASSED
tests/observability/test_health_metrics.py::test_balancer_health PASSED
tests/observability/test_health_metrics.py::test_metrics_recorded_after_request PASSED
tests/unit/test_routing.py::test_load_routes_minimal PASSED
tests/unit/test_routing.py::test_unknown_model PASSED
tests/unit/test_routing.py::test_smooth_wrr_equal_weights_order PASSED
tests/unit/test_routing.py::test_smooth_wrr_weighted_distribution PASSED
tests/unit/test_routing.py::test_router_shared_model_sequence PASSED
tests/unit/test_routing.py::test_no_backends_empty_list_invalid_at_load PASSED

============================== 19 passed in ~0.6s ==============================
```

Число тестов и время могут слегка отличаться при другой версии Python/pytest.
