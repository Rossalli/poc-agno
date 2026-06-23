# Scrum Backlog — Task Management REST API (MVP v1)

---

## Milestone 1 — Project Scaffold & Development Environment

- [ ] Create the project root directory layout with all required folders and empty `__init__.py` files (`app/`, `app/routers/`, `tests/`)
- [ ] Create `requirements.txt` with all dependencies pinned to exact versions (`fastapi==0.115.*`, `pydantic==2.9.*`, `uvicorn==0.32.*`, `pytest==8.3.*`, `httpx`)
- [ ] Verify clean install in a fresh Python 3.12 virtual environment and confirm all packages are importable at the pinned versions
- [ ] Create stub placeholder files for all modules (`app/main.py`, `app/routers/tarefas.py`, `app/schemas.py`, `app/service.py`, `app/repository.py`, `app/error_handlers.py`)
- [ ] Implement `app/main.py` with a `FastAPI` instance (`debug=False`, title, version, description metadata)
- [ ] Add `GET /health` route to `app/main.py` returning `{"status": "ok"}` and verify `GET /docs` and `GET /openapi.json` are accessible
- [ ] Document the `uvicorn app.main:app --workers 1` startup command in `README.md` and confirm server starts without errors
- [ ] Write `tests/test_main.py` with `test_debug_is_false()` and `test_health_endpoint()` smoke tests
- [ ] Configure `pytest.ini` or `pyproject.toml` with `testpaths = ["tests"]` and any required `asyncio_mode` setting
- [ ] Implement `tests/conftest.py` with a function-scoped `client` fixture using Starlette `TestClient` (stub dependency override placeholder until Milestone 2)
- [ ] Verify `pytest --co -q` collects with zero errors and exit code 0, and confirm `tests/conftest.py` imports cleanly

---

## Milestone 2 — Domain Model, Repository Abstraction & In-Memory Implementation

- [ ] Implement `StatusTarefa` enum in `app/schemas.py` with exactly two values (`pendente`, `concluída`) and write `tests/test_models.py` TC-2.1.1 and TC-2.1.2
- [ ] Implement the `Tarefa` domain entity (dataclass or internal Pydantic model) with all required fields (`id`, `titulo`, `descricao`, `status`, `data_criacao`) ensuring `data_criacao` is UTC-aware
- [ ] Write TC-2.1.3 verifying `Tarefa` construction and UTC-awareness of `data_criacao`, and run the full `test_models.py` suite to green
- [ ] Implement `TarefaRepository` as a `typing.Protocol` in `app/repository.py` with all four method signatures (`save`, `find_by_id`, `find_all`, `delete`)
- [ ] Run a type-checker (mypy or pyright) against `app/repository.py` to validate Protocol method signatures before proceeding
- [ ] Write TC-2.2.1 confirming the Protocol is importable and exposes the correct method names
- [ ] Implement `InMemoryTarefaRepository` with `_store: dict[str, Tarefa]` and the `save` method; write and pass TC-2.3.1
- [ ] Implement `find_by_id` on `InMemoryTarefaRepository`; write and pass TC-2.3.2
- [ ] Implement `find_all` with optional `status` filter on `InMemoryTarefaRepository`; write and pass TC-2.3.3, TC-2.3.4, TC-2.3.5
- [ ] Implement `delete` on `InMemoryTarefaRepository`; write and pass TC-2.3.6, TC-2.3.7, TC-2.3.8
- [ ] Run type-checker to confirm `InMemoryTarefaRepository` satisfies the `TarefaRepository` Protocol
- [ ] Create `app/dependencies.py` with the `_repository` singleton and `get_repository()` function; write and pass TC-2.4.1
- [ ] Update `tests/conftest.py` to override `get_repository` dependency with a fresh `InMemoryTarefaRepository()` per test function
- [ ] Write TC-2.4.2 isolation tests (`test_isolation_a`, `test_isolation_b`) and verify no state leakage between tests by running with randomised order

---

## Milestone 3 — Pydantic Schemas & Service Layer

- [ ] Implement `TarefaCreate` Pydantic schema in `app/schemas.py` with `titulo` (required, non-empty string) and `descricao` (optional string) fields
- [ ] Implement `TarefaResponse` Pydantic schema with all output fields (`id`, `titulo`, `descricao`, `status`, `data_criacao`) and configure `model_config` for ORM/dataclass compatibility
- [ ] Write unit tests for `TarefaCreate` covering: valid input, missing `titulo`, empty string `titulo`, and optional `descricao` defaulting correctly
- [ ] Write unit tests for `TarefaResponse` covering: correct serialisation of all fields and UTC-aware `data_criacao` round-trip
- [ ] Implement `TarefaService.criar_tarefa(data: TarefaCreate) -> TarefaResponse` in `app/service.py` generating a UUID v4 `id`, setting `status=pendente`, stamping `data_criacao`, calling `repo.save()`, and returning a `TarefaResponse`
- [ ] Write unit tests for `criar_tarefa` covering: returned `id` is a valid UUID, `status` defaults to `pendente`, `data_criacao` is UTC-aware, and `titulo`/`descricao` are persisted correctly
- [ ] Implement `TarefaService.listar_tarefas(status: StatusTarefa | None) -> list[TarefaResponse]` calling `repo.find_all()` with optional filter
- [ ] Write unit tests for `listar_tarefas` covering: empty list on empty store, all tasks returned with no filter, filtered results by status, and no cross-status contamination
- [ ] Implement `TarefaService.obter_tarefa(id: str) -> TarefaResponse` raising a domain-level `NotFoundError` (or equivalent) when the task does not exist
- [ ] Write unit tests for `obter_tarefa` covering: successful retrieval by ID and `NotFoundError` raised for unknown ID
- [ ] Implement `TarefaService.atualizar_tarefa(id: str, data: TarefaUpdate) -> TarefaResponse` applying partial updates (titulo, descricao, status) and raising `NotFoundError` for unknown ID
- [ ] Write unit tests for `atualizar_tarefa` covering: updating each field individually, updating multiple fields simultaneously, `NotFoundError` for unknown ID, and confirming unchanged fields are preserved
- [ ] Implement `TarefaService.deletar_tarefa(id: str) -> None` calling `repo.delete()` and raising `NotFoundError` when `delete` returns `False`
- [ ] Write unit tests for `deletar_tarefa` covering: successful deletion removes the task from the store and `NotFoundError` raised for unknown ID
- [ ] Run the full Milestone 3 test suite to green and confirm no imports from the HTTP/router layer exist in `app/service.py`

---

## Milestone 4 — HTTP Routing Layer

- [ ] Implement `POST /tarefas` route in `app/routers/tarefas.py` wired to `TarefaService.criar_tarefa`, returning HTTP 201 with `TarefaResponse` body
- [ ] Write integration tests for `POST /tarefas` covering: 201 on valid payload, response body contains all expected fields, `id` is a UUID string, `status` is `"pendente"`, and `data_criacao` is present
- [ ] Write integration tests for `POST /tarefas` error cases: 422 on missing `titulo`, 422 on empty string `titulo`, and 422 on completely empty body
- [ ] Implement `GET /tarefas` route returning HTTP 200 with `list[TarefaResponse]`, supporting optional `?status=` query parameter
- [ ] Write integration tests for `GET /tarefas` covering: empty list on empty store, all tasks returned with no filter, filtered by `pendente`, filtered by `concluída`, and 422 on invalid `status` query value
- [ ] Implement `GET /tarefas/{id}` route returning HTTP 200 with `TarefaResponse` or 404 when not found
- [ ] Write integration tests for `GET /tarefas/{id}` covering: 200 with correct body for existing task and 404 with correct error body for unknown ID
- [ ] Implement `PUT /tarefas/{id}` route wired to `TarefaService.atualizar_tarefa`, returning HTTP 200 with updated `TarefaResponse`
- [ ] Write integration tests for `PUT /tarefas/{id}` covering: 200 on valid partial update, each field updated correctly, 404 for unknown ID, and 422 for invalid `status` value in body
- [ ] Implement `DELETE /tarefas/{id}` route returning HTTP 204 No Content on success
- [ ] Write integration tests for `DELETE /tarefas/{id}` covering: 204 on successful deletion, subsequent `GET` returns 404, and 404 when deleting unknown ID
- [ ] Register `app/routers/tarefas.py` router on `app/main.py` with the `/tarefas` prefix and verify `GET /openapi.json` reflects all five routes

---

## Milestone 5 — Error Handling & Response Consistency

- [ ] Implement a custom exception handler in `app/error_handlers.py` for `NotFoundError` mapping to HTTP 404 with body `{"detail": "<message>"}` and register it on the FastAPI app
- [ ] Implement a custom handler for Pydantic `RequestValidationError` returning HTTP 422 with a structured error body listing all invalid fields
- [ ] Write integration tests for the 404 handler: correct status code, correct `Content-Type: application/json`, and `detail` field present in body for each route that can 404
- [ ] Write integration tests for the 422 handler: correct status code on each invalid-input scenario identified in Milestone 4, and error body identifies the offending field(s)
- [ ] Verify all 2xx responses include `Content-Type: application/json` header and that 204 responses have no body
- [ ] Audit all routes to confirm no unhandled exceptions propagate as HTTP 500 for any documented input scenario; write a regression test for each confirmed-safe edge case
- [ ] Confirm `GET /openapi.json` documents 404 and 422 response schemas for all applicable routes

---

## Milestone 6 — Quality Hardening & Delivery Preparation

- [ ] Run the complete test suite and achieve 100% pass rate; record total test count and execution time in `README.md`
- [ ] Measure code coverage with `pytest --cov=app`; identify and fill any gaps below the project target threshold
- [ ] Write end-to-end workflow integration test: create task → list tasks → get by ID → update status → delete → confirm 404
- [ ] Write concurrency-safety note in `README.md` documenting the single-worker constraint (`--workers 1`) and in-memory state limitations
- [ ] Review all route response models in OpenAPI output and confirm field names, types, and example values match the specification
- [ ] Perform a manual exploratory test session against the running server using `/docs` UI; document any discrepancies found and resolve them
- [ ] Clean up all placeholder/stub code, remove temporary test files created during scaffolding, and ensure no `TODO` comments remain in production code
- [ ] Final `pip install -r requirements.txt` in a clean virtual environment, full test suite run, and server smoke-test; record results as the release sign-off checklist in `README.md`