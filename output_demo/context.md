# Project Context Document — Task Management REST API

> **Constitution version:** 1.0.0 · **User Story:** US-01 · **Epic:** Personal Task Management · **Status:** Ready for Development

---

## 1. Problem Statement

Individuals need a lightweight, programmatic way to manage personal tasks without relying on a graphical interface. There is currently no dedicated API that allows a consumer to create, query, complete, and remove tasks through simple HTTP calls. This gap prevents automation, scripting, and headless integration with task workflows.

---

## 2. Project Purpose

Deliver the **MVP (v1) of a Task Management REST API** that exposes four core operations over tasks via HTTP. The primary goal is to **validate the essential task-management flow** before investing in persistence infrastructure, multi-user support, or authentication. The API must be simple, predictable, and fully testable from day one.

---

## 3. Success Metrics

| # | Metric | Target |
|---|--------|--------|
| SM-01 | All four functional requirements (RF-01 to RF-04) implemented and passing | 100% |
| SM-02 | All acceptance criteria scenarios (CA-01 to CA-04) covered by automated tests | 100% |
| SM-03 | Automated test suite uses state-reset fixtures; no test depends on execution order | Mandatory |
| SM-04 | OpenAPI/Swagger documentation auto-generated and reviewed | Mandatory |
| SM-05 | README explicitly documents data ephemerality | Mandatory |
| SM-06 | No stack traces exposed in error responses | Mandatory |

---

## 4. Target Users

| User Type | Description |
|-----------|-------------|
| **API Consumer / Developer** | Any client (script, tool, or service) that interacts with the API over HTTP to manage tasks programmatically, without needing a graphical interface. |

> **Note:** This version is single-tenant. There is no concept of user identity, authentication, or data isolation per user in scope.

---

## 5. Key Constraints

### Architectural Constraints
| Constraint | Detail | Source |
|------------|--------|--------|
| **In-memory persistence only** | Storage uses native Python `dict`/`list` structures. No database, ORM, or external cache is permitted. | Art. I |
| **Abstract repository interface** | Data access MUST be behind a `TarefaRepository` interface/protocol. Endpoints must not depend directly on the concrete storage structure. | Art. II |
| **Single worker execution** | The API MUST run with a single Uvicorn worker (`--workers 1`). Multiple workers do not share in-memory state and would cause visible inconsistency. | Art. XII |
| **No generic PATCH endpoint** | State transitions are expressed as explicit actions only (e.g., `POST /tarefas/{id}/concluir`). A generic partial-update endpoint is not permitted in this version. | Art. V |

### Technology Stack (Non-Negotiable)
| Layer | Choice | Notes |
|-------|--------|-------|
| Language | Python 3.x | — |
| Web Framework | FastAPI | Validation via Pydantic |
| Persistence | Native in-memory structure | `dict`/`list`, behind repository interface (Art. II) |
| Testing | pytest + `TestClient` | Mandatory isolation per test (Art. X) |
| Runtime | Uvicorn, single worker | Art. XII |

---

## 6. Compliance & Regulatory Context

This MVP has no authentication, authorization, or user data isolation. As a consequence:

- **No personal data is stored or processed** — the API manages generic task records only.
- **Data ephemerality is a deliberate product decision**, not a defect, and must be prominently documented in the README and OpenAPI/Swagger description (Art. XI).
- **Breaking changes to the API contract** (e.g., changing the `id` type from UUID to integer) require explicit versioning (e.g., `/v2`) and must not be introduced silently (Governance Rule 3).
- **Constitution supremacy:** In any conflict between this constitution and any other artifact (spec, plan, code), the constitution prevails. Amendments must be explicit and versioned (Preamble).

---

## 7. Out of Scope

The following are explicitly excluded from this version:

- Authentication and authorization.
- Multi-user support / per-user data isolation.
- Database persistence (any RDBMS, NoSQL, or external cache).
- Editing the `titulo` or `descricao` of an already-created task.
- Pagination on the task listing endpoint.
- Horizontal scaling / multi-worker deployment.

---

## 8. Existing System Landscape

There is **no pre-existing system** to integrate with or migrate from. This is a greenfield MVP. The in-memory repository is the sole storage mechanism. The architecture is intentionally designed for future extensibility: replacing the in-memory repository with a shared backend (Art. II) is the defined migration path when persistence or horizontal scaling becomes a requirement.

---

## 9. Domain Concepts (Ubiquitous Language)

All API field names and status values are in **Portuguese**, consistent with the business domain (Art. III). The following terms are canonical across story, code, and API contract:

| Term | Type | Definition |
|------|------|------------|
| `tarefa` | Entity | A task managed by the system. The core domain object. |
| `id` | UUID v4 (string) | Unique identifier, auto-generated at creation. Represented as a string in JSON. Never sequential. |
| `titulo` | string | The task title. **Required**, must not be empty. |
| `descricao` | string \| null | Optional free-text description of the task. |
| `status` | enum | The lifecycle state of a task. Allowed values: `"pendente"` (pending) and `"concluída"` (completed). Any other value is a validation error (422). |
| `data_criacao` | datetime (ISO 8601, UTC) | Timestamp of task creation, auto-generated. Always in UTC with `Z` suffix (e.g., `2026-06-19T14:32:00Z`). Timezone conversion is the client's responsibility. |
| **Concluir** | Action | The explicit state transition that marks a task as `"concluída"`. Exposed as `POST /tarefas/{id}/concluir`. Idempotent: calling it on an already-completed task returns `200 OK` with no side effects. |
| **Repositório** | Pattern | The abstract interface (`TarefaRepository`) that decouples business logic and endpoints from the concrete storage implementation. |
| **Efemeridade** | Property | The intentional characteristic that all data is lost on process restart. Not a bug; a documented product decision for this phase. |

### Endpoint Contract Summary

| Method | Route | RF | Description |
|--------|-------|----|-------------|
| `POST` | `/tarefas` | RF-01 | Creates a new task |
| `GET` | `/tarefas` | RF-02 | Lists tasks (optional filter `?status=`) |
| `POST` | `/tarefas/{id}/concluir` | RF-03 | Marks a task as completed (idempotent) |
| `DELETE` | `/tarefas/{id}` | RF-04 | Removes a task |

### HTTP Status Code Semantics

| Code | Meaning in this domain |
|------|------------------------|
| `201 Created` | Task successfully created |
| `200 OK` | Successful read or state-transition operation |
| `204 No Content` | Task successfully deleted |
| `404 Not Found` | No task exists for the given `id` |
| `422 Unprocessable Entity` | Schema/validation violation (missing `titulo`, invalid `status` value) |

---

## 10. Stakeholders & Decision Authority

| Role | Authority |
|------|-----------|
| **Constitution** | Supreme authority. Overrides all other artifacts in case of conflict. Amendments require explicit justification, semantic version increment, and updated amendment date. |
| **Development Team** | Holds implementation decisions for any aspect not covered by a specific Article, provided Articles I and II are not violated. |
| **API Consumer** | Responsible for timezone conversion of `data_criacao`; the API always returns UTC. |

> No personal names, contact details, or individual identifiers are recorded in this document.

---

## 11. Assumptions & Dependencies

| # | Assumption / Dependency | Impact if Invalid |
|---|-------------------------|-------------------|
| A-01 | The process runs as a **single Uvicorn worker** at all times during this phase. | Multiple workers would cause in-memory state inconsistency, producing incorrect responses. |
| A-02 | Data loss on process restart is **acceptable** to all consumers of this API version. | If persistence is required, Art. I must be formally amended and the repository (Art. II) replaced. |
| A-03 | All consumers of the API operate in a **single-tenant context** and do not require data isolation. | Multi-tenancy requires a formal amendment and a new authentication/authorization layer. |
| A-04 | Python 3.x, FastAPI, Pydantic, pytest, and Uvicorn are available in the development environment. | Any missing dependency blocks implementation. |
| A-05 | The `uuid` standard library module is sufficient for UUID v4 generation. | No external dependency needed for ID generation. |
| A-06 | Test state is fully reset via pytest fixtures before each test; no shared mutable state between tests. | Flaky or order-dependent tests would invalidate the test suite. |
| A-07 | Future evolution (database, multi-user) will be handled via a **formal amendment** to the constitution and a swap of the repository implementation, not by patching endpoints directly. | Violating this assumption creates tight coupling and expensive refactoring. |

---

## 12. Source References

| Document | Location | Version |
|----------|----------|---------|
| User Story US-01 (História de Usuário) | `Rossalli/todo-api-context` → `main/historia` | — |
| Project Constitution (Constituição) | `Rossalli/todo-api-context` → `main/constitution.md` | 1.0.0 · Ratified 2026-06-19 |