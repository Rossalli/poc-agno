# Implementation Plan — Task Management REST API (MVP v1)

---

## Overview

This plan translates the technical specification into six sequential milestones. Each milestone produces a testable, independently verifiable increment. Milestones 1–3 establish the foundation; Milestones 4–5 deliver the full feature set; Milestone 6 hardens quality and prepares for delivery.

**Legend:**
- 🔴 **HIGH RISK** — architectural or cross-cutting concern; failure blocks downstream work
- 🟡 **MEDIUM RISK** — isolated risk with known mitigation
- 🔗 **DEPENDS ON** — explicit task dependency noted inline

---

## Milestone 1 — Project Scaffold & Development Environment

**Goal:** A runnable, empty FastAPI application with all dependencies pinned, the test harness wired, and CI-ready project structure in place. No business logic yet.

---

### Task 1.1 — Initialize repository structure and dependency manifest

**Description:**
Create the project directory layout and `requirements.txt` with all dependencies pinned to exact versions as specified.

```
project-root/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── routers/
│   │   ├── __init__.py
│   │   └── tarefas.py
│   ├── schemas.py
│   ├── service.py
│   ├── repository.py
│   └── error_handlers.py
├── tests/
│   ├── __init__.py
│   └── conftest.py
├── requirements.txt
└── README.md
```

`requirements.txt` must pin:
- `fastapi==0.115.*`
- `pydantic==2.9.*`
- `uvicorn==0.32.*`
- `pytest==8.3.*`
- `httpx` (required by Starlette `TestClient`)

**Definition of Done:**
- Directory structure exists and matches the layout above.
- `pip install -r requirements.txt` completes without errors in a clean Python 3.12 virtual environment.
- All specified packages are importable.

**Test Criteria:**
```bash
# TC-1.1.1: Clean install succeeds
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# Expected: exit code 0, no dependency conflicts

# TC-1.1.2: Version verification
python -c "import fastapi; assert fastapi.__version__.startswith('0.115')"
python -c "import pydantic; assert pydantic.__version__.startswith('2.9')"
python -c "import uvicorn; assert uvicorn.__version__.startswith('0.32')"
python -c "import pytest; assert pytest.__version__.startswith('8.3')"
# Expected: all assertions pass silently
```

---

### Task 1.2 — Bootstrap minimal FastAPI application 🔴 HIGH RISK

**Description:**
Implement `app/main.py` with a minimal FastAPI instance. This is the architectural foundation that all other components depend on.

Requirements:
- `FastAPI` instance created with `debug=False`.
- Application metadata set: `title="API de Gerenciamento de Tarefas"`, `version="1.0.0"`, `description` noting ephemeral in-memory storage.
- A health-check route `GET /health` returning `{"status": "ok"}` for smoke-testing.
- Uvicorn launch configured for `--workers 1` (documented in README, enforced in startup command).

**Definition of Done:**
- `uvicorn app.main:app --workers 1` starts without errors.
- `GET /health` returns `200 {"status": "ok"}`.
- `GET /docs` and `GET /openapi.json` are accessible and return valid OpenAPI content.
- `debug=False` is confirmed in the FastAPI instance configuration.

**Test Criteria:**
```bash
# TC-1.2.1: Server starts
uvicorn app.main:app --workers 1 --port 8000 &
sleep 2
curl -s http://localhost:8000/health | python -m json.tool
# Expected: {"status": "ok"}

# TC-1.2.2: OpenAPI schema accessible
curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/openapi.json
# Expected: 200

# TC-1.2.3: debug=False (automated)
# In tests/test_main.py:
from app.main import app
def test_debug_is_false():
    assert app.debug is False
```

> 🔴 **Risk:** All subsequent tasks import from `app.main`. If the module structure is incorrect, the entire test suite fails to collect. Validate import paths before proceeding to Task 1.3.

---

### Task 1.3 — Configure pytest and base test fixtures

**Description:**
Implement `tests/conftest.py` with the base fixture infrastructure. This establishes the test isolation pattern required by SM-03 and A-06.

Requirements:
- A `client` fixture using Starlette `TestClient` that provides a fresh application state per test function (scope `"function"`).
- The fixture must use `app.dependency_overrides` to inject a clean repository instance for every test (pattern to be completed in Milestone 2 once the repository exists; stub with a placeholder for now).
- `pytest.ini` or `pyproject.toml` section configuring `testpaths = ["tests"]` and `asyncio_mode` if needed.

**Definition of Done:**
- `pytest tests/` collects and runs with zero errors (no tests yet, but collection must succeed).
- The `client` fixture is importable and yields a `TestClient` instance.
- Running `pytest --co` shows no import errors.

**Test Criteria:**
```bash
# TC-1.3.1: Test collection succeeds with zero errors
pytest --co -q
# Expected: "no tests ran" or empty collection, exit code 0 (not 1/2)

# TC-1.3.2: conftest imports cleanly
python -c "import tests.conftest"
# Expected: no ImportError

# TC-1.3.3: TestClient instantiates
# In tests/test_scaffold.py (temporary):
def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
```

> 🔗 **Depends on:** Task 1.2 (requires `app.main:app` to exist).

---

## Milestone 2 — Domain Model, Repository Abstraction & In-Memory Implementation

**Goal:** The complete data layer is in place — domain entity, repository interface, and in-memory implementation — fully tested in isolation before any HTTP layer is built.

---

### Task 2.1 — Define `StatusTarefa` enum and `Tarefa` domain entity

**Description:**
Implement the core domain model in `app/schemas.py` (or a dedicated `app/models.py` if preferred for separation).

Requirements:
- `StatusTarefa` enum with exactly two values: `pendente = "pendente"` and `concluída = "concluída"`.
- `Tarefa` dataclass or Pydantic `BaseModel` (internal domain model, not the API schema) with fields: `id: str`, `titulo: str`, `descricao: str | None`, `status: StatusTarefa`, `data_criacao: datetime`.
- `data_criacao` must be timezone-aware UTC (`datetime.now(timezone.utc)`).
- No field accepts an empty `titulo` at the model level.

**Definition of Done:**
- `StatusTarefa` has exactly two members; any other string is not a valid member.
- `Tarefa` instances are constructible with all required fields.
- `data_criacao` on a newly constructed `Tarefa` is UTC-aware.

**Test Criteria:**
```python
# tests/test_models.py

# TC-2.1.1: Enum values
from app.schemas import StatusTarefa
def test_status_enum_values():
    assert StatusTarefa.pendente.value == "pendente"
    assert StatusTarefa.concluída.value == "concluída"
    assert len(StatusTarefa) == 2

# TC-2.1.2: Invalid enum value raises
def test_invalid_status_raises():
    with pytest.raises((ValueError, KeyError)):
        StatusTarefa("invalido")

# TC-2.1.3: Tarefa construction
from app.models import Tarefa  # adjust import path
from datetime import timezone
def test_tarefa_utc_aware():
    t = Tarefa(id="uuid", titulo="Test", descricao=None,
               status=StatusTarefa.pendente,
               data_criacao=datetime.now(timezone.utc))
    assert t.data_criacao.tzinfo is not None
```

---

### Task 2.2 — Define `TarefaRepository` abstract interface 🔴 HIGH RISK

**Description:**
Implement the repository Protocol/ABC in `app/repository.py`. This interface is the architectural seam between the domain/service layer and storage — all service logic must depend only on this abstraction (RF-008, Art. II).

Required interface methods:
```python
def save(self, tarefa: Tarefa) -> Tarefa: ...
def find_by_id(self, id: str) -> Tarefa | None: ...
def find_all(self, status: StatusTarefa | None = None) -> list[Tarefa]: ...
def delete(self, id: str) -> bool: ...  # returns False if not found
```

Use `typing.Protocol` (structural subtyping) to allow `InMemoryTarefaRepository` to satisfy the interface without explicit inheritance.

**Definition of Done:**
- `TarefaRepository` is a `Protocol` with all four methods declared.
- A type-checker (mypy or pyright) confirms `InMemoryTarefaRepository` satisfies the protocol (verified in Task 2.3).
- The interface module has no import of any concrete implementation.

**Test Criteria:**
```python
# TC-2.2.1: Protocol is importable and has correct method signatures
from app.repository import TarefaRepository
import inspect
def test_protocol_methods():
    methods = {"save", "find_by_id", "find_all", "delete"}
    assert methods.issubset({m for m in dir(TarefaRepository)
                              if not m.startswith("_")})
```

> 🔴 **Risk:** If the interface is defined incorrectly (e.g., wrong return types), the service layer (Milestone 3) will be built on a broken contract. Validate method signatures with a type-checker before Task 2.3.

---

### Task 2.3 — Implement `InMemoryTarefaRepository` 🔗

**Description:**
Implement the concrete in-memory repository in `app/repository.py` (same file, below the Protocol, or in a separate `app/in_memory_repository.py`).

Requirements:
- Internal state: `_store: dict[str, Tarefa]` initialized as empty dict.
- `save`: inserts or replaces entry by `tarefa.id`; returns the saved `Tarefa`.
- `find_by_id`: returns `Tarefa` if key exists, `None` otherwise.
- `find_all`: returns all values if `status=None`; filters by `status` otherwise. Returns `[]` for empty store or no matches.
- `delete`: removes key if present and returns `True`; returns `False` if key not found.
- No external dependencies; pure Python stdlib.

**Definition of Done:**
- All four interface methods are implemented and pass their unit tests.
- A type-checker confirms `InMemoryTarefaRepository` satisfies `TarefaRepository` Protocol.
- `find_all` with no filter returns all tasks; with filter returns only matching tasks.
- `delete` on a non-existent ID returns `False` without raising.

**Test Criteria:**
```python
# tests/test_repository.py

# TC-2.3.1: save and find_by_id round-trip
def test_save_and_find(repo):
    tarefa = make_tarefa(titulo="Test")
    repo.save(tarefa)
    result = repo.find_by_id(tarefa.id)
    assert result is not None
    assert result.titulo == "Test"

# TC-2.3.2: find_by_id returns None for unknown id
def test_find_unknown_returns_none(repo):
    assert repo.find_by_id("nonexistent-uuid") is None

# TC-2.3.3: find_all with no filter returns all
def test_find_all_no_filter(repo):
    repo.save(make_tarefa(status=StatusTarefa.pendente))
    repo.save(make_tarefa(status=StatusTarefa.concluída))
    assert len(repo.find_all()) == 2

# TC-2.3.4: find_all with status filter
def test_find_all_filtered(repo):
    repo.save(make_tarefa(status=StatusTarefa.pendente))
    repo.save(make_tarefa(status=StatusTarefa.concluída))
    assert len(repo.find_all(status=StatusTarefa.pendente)) == 1

# TC-2.3.5: find_all returns empty list when store is empty
def test_find_all_empty(repo):
    assert repo.find_all() == []

# TC-2.3.6: delete existing returns True
def test_delete_existing(repo):
    tarefa = make_tarefa()
    repo.save(tarefa)
    assert repo.delete(tarefa.id) is True
    assert repo.find_by_id(tarefa.id) is None

# TC-2.3.7: delete non-existing returns False
def test_delete_nonexistent(repo):
    assert repo.delete("ghost-id") is False

# TC-2.3.8: O(1) access pattern (design verification)
# Confirm _store is a dict (not a list)
def test_store_is_dict(repo):
    assert isinstance(repo._store, dict)
```

> 🔗 **Depends on:** Task 2.1 (`Tarefa` model), Task 2.2 (`TarefaRepository` Protocol).

---

### Task 2.4 — Wire repository singleton into dependency injection

**Description:**
Update `app/main.py` to instantiate `InMemoryTarefaRepository` once (singleton per process) and expose it via a `get_repository()` dependency function.

Requirements:
```python
# app/dependencies.py (new file)
from app.repository import InMemoryTarefaRepository

_repository = InMemoryTarefaRepository()

def get_repository() -> InMemoryTarefaRepository:
    return _repository
```

Update `tests/conftest.py` to override this dependency with a fresh `InMemoryTarefaRepository()` per test function using `app.dependency_overrides`.

**Definition of Done:**
- `get_repository()` returns the same instance on repeated calls within a process.
- Test fixture overrides the dependency so each test starts with an empty store.
- Running the existing test suite with the override in place shows no state leakage between tests.

**Test Criteria:**
```python
# TC-2.4.1: Singleton returns same instance
from app.dependencies import get_repository
def test_singleton():
    assert get_repository() is get_repository()

# TC-2.4.2: Test isolation — state does not leak between tests
def test_isolation_a(client):
    # Adds a task; verified in test_isolation_b that it is gone
    client.post("/tarefas", json={"titulo": "Isolation A"})

def test_isolation_b(client):
    # Must see empty list regardless of test_isolation_a
    response = client.get("/tarefas")
    assert response.json() == []
# Run with: pytest -p randomly tests/ (order-independent)
```

> 🔗 **Depends on:** Task 1.3 (conftest), Task 2.3 (repository implementation).

---

## Milestone 3 — Pydantic Schemas & Service Layer

**Goal:** All input/output schemas are validated and all business logic rules are implemented and unit-tested before any HTTP routing is wired.

---

### Task 3.1 — Implement Pydantic schemas (`TarefaCreate`, `TarefaResponse`)

**Description:**
Implement API-facing schemas in `app/schemas.py`.

**`