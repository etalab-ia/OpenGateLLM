# OpenGateLLM

OpenAI-compatible API gateway (FastAPI, Postgres, Redis, OpenFGA) routing requests to model providers. Python ≥ 3.12, managed with `uv`. New and changed code follows the clean architecture below; read existing code for the same resource before writing.

- **Git history is linear.** Never merge (`git merge`, `git pull` without `--rebase`). Update with `git pull --rebase origin main`; after rewriting pushed commits, `git push --force-with-lease`.
- **Do not edit generated docs:** `docs/redoc-static.html`, `docs/src/content/docs/configuration/configuration_file.mdx`.

---

## Architecture

**Dependency rule:** `infrastructure → use_cases → domain`. The domain imports neither FastAPI nor SQL.

| Layer             | Location                                                     |
|-------------------|--------------------------------------------------------------|
| Domain            | `api/domain/<context>/` (entities, errors, ports, views)     |
| Use cases         | `api/use_cases/<area>/`                                      |
| Endpoints         | `api/infrastructure/fastapi/endpoints/`                      |
| API schemas       | `api/infrastructure/fastapi/schemas/`                        |
| Postgres adapters | `api/infrastructure/postgres/_postgres<entity>repository.py` |
| Authorization     | `api/domain/authorization/` + `api/infrastructure/openfga/`  |
| Composition root  | `api/app.py`, `api/dependencies.py` (DI), `api/lifespan.py`  |

Admin CRUD is grouped per resource (`api/use_cases/admin/roles/`, `endpoints/admin/roles.py`, `schemas/admin/roles.py`); everything else stays flat under its area.

Configuration (`api/infrastructure/configuration/`) is read lazily: library modules never read it at import time. `create_app` stores it on `app.state`; DI factories take `Depends(get_app_configuration)`.

Reference implementations:

| Pattern                      | Example                                                                                 |
|------------------------------|-----------------------------------------------------------------------------------------|
| Create with domain errors    | `endpoints/admin/keys.py` + `api/use_cases/admin/keys/_createkeyusecase.py`             |
| Full CRUD, paginated list    | `endpoints/admin/roles.py`, `endpoints/admin/routers.py`                                |
| Read-only projection         | `endpoints/models.py` (`ModelQuery` + `ModelView`)                                      |
| Model-forward (autocommit)   | embeddings, OCR, rerank, audio transcriptions                                           |
| Model-forward with streaming | `endpoints/chat.py` + `api/use_cases/chat/`, `endpoints/responses.py` + `api/use_cases/responses/` |
| Self-service scoped to user  | `endpoints/keys.py` (admin key use cases with `user_id=authenticated_user.id`)          |

## Adding a feature

```
- [ ] Domain entity + errors in api/domain/<context>/
- [ ] Repository port in api/domain/<context>/_<entity>repository.py — or query port + view for a read-only projection
- [ ] SQL model in api/infrastructure/postgres/models.py if the schema changes, then an Alembic revision: uv run alembic -c api/alembic.ini revision --autogenerate -m "<slug>" (rules: docs/src/content/docs/contributing/sql.mdx)
- [ ] Postgres adapter in api/infrastructure/postgres/_postgres<entity>repository.py
- [ ] Use case in api/use_cases/<area>/_<verb><noun>usecase.py
- [ ] Export from domain/__init__.py, use_cases/__init__.py, postgres/__init__.py
- [ ] DI factory in api/dependencies.py — pick transactional vs autocommit session
- [ ] API schemas in api/infrastructure/fastapi/schemas/
- [ ] HTTP exceptions in api/infrastructure/fastapi/endpoints/exceptions.py
- [ ] Endpoint in api/infrastructure/fastapi/endpoints/
- [ ] EndpointRoute member in api/infrastructure/fastapi/routes.py (plus a ProviderEndpoint member in api/domain/provider/entities.py for a model-forward capability)
- [ ] Route registration (below) — a new endpoint module is invisible until its router is registered
- [ ] Tests: unit use case (every distinct execute() branch) + integration endpoint (happy path, auth, error mapping) + repository if new query/column + domain entity if new method + ForwardScenario if the use case calls a provider
```

### Route registration

- **New top-level module** (`endpoints/<area>.py`): declare `router = APIRouter(prefix="/v1", tags=[RouterName.X.title()])` and add a `RouterName` member pointing at the module (`api/infrastructure/fastapi/routes.py`). `_register_routers` only imports modules listed there.
- **New admin resource** (`endpoints/admin/<resource>.py`): no `RouterName` member. Import the shared `router` from `api.infrastructure.fastapi.endpoints.admin` and add the module to the side-effect import list in `endpoints/admin/__init__.py`.
- **Route in an existing module**: an `EndpointRoute` member and the handler.

`RouterName` (switchable routers), `EndpointRoute` (mount paths) and `ProviderEndpoint` (domain capabilities) are separate on purpose; do not merge them, and do not build `EndpointRoute` values from `RouterName`. Their shared values are a contract: `usage.endpoint`, the `GET /v1/usage` filter and Langfuse trace names hold them, so changing one is a data migration **and** a breaking API change.

---

## Naming

| Kind              | Pattern                                                   | Example                                                       |
|-------------------|-----------------------------------------------------------|---------------------------------------------------------------|
| Use case file     | `_<verb><noun>usecase.py`                                 | `_getrolesusecase.py`, `_getoneroleusecase.py`                |
| Use case / Command / Success | `<Verb><Noun>UseCase` / `Command` / `UseCaseSuccess` | `GetOneRoleUseCase`, `GetOneRoleCommand`                |
| Domain error      | `<Noun><Problem>Error`                                    | `RoleNotFoundError`                                           |
| Read model / port | `<Noun>View` / `<Noun>Query` in `_<noun>query.py`         | `ModelView`, `ModelQuery`                                     |
| HTTP exception    | `<Noun><Problem>HTTPException`                            | `RoleNotFoundHTTPException`                                   |
| Request body      | `Create<Noun>Body` / `Update<Noun>Body`                   | `CreateRoleBody`                                              |
| Response          | `<Noun>Response` / `<Noun>sResponse`                      | `RoleResponse`, `RolesResponse`                               |
| DI factory        | `<verb>_<noun>_use_case_factory`                          | `get_one_role_use_case_factory`                               |
| Postgres adapter  | `_postgres<entity>repository.py`, singular                | `_postgreskeyrepository.py` (not `_postgresrolesrepository.py`, legacy) |
| Entity unit tests | `api/tests/unit/domain/<domain>/test_<domain>entities.py` | `test_userentities.py`                                        |

Verbs: `Create`, `Update`, `Delete`, `Get<Plural>` (list), `GetOne<Noun>` (by id) — never `Get<Noun>`.

An API credential is a **key** (`Key`, `/admin/keys`), never a `token`.

## Domain

- **Entities are Pydantic `BaseModel` (from `api.domain`), never `@dataclass`**: a dataclass validates nothing and skips the `UtcDatetime` normalization. The `with_*` helpers rely on `model_copy(update=...)`.
- `@dataclass` only for domain errors and `Command` / `UseCaseSuccess`.
- A primitive whose values carry several meanings gets a value object: a frozen `RootModel` that answers the questions instead of letting each reader compare the raw value (`QosLimit`: unlimited, closed, or a number). Only the boundary sees the primitive: request schemas, the configuration file and the database keep it, the endpoint or the lifespan converts it when building the command, and a response schema converts it back. `model_copy` does not validate, so a `with_*` helper takes the value object, never the primitive.
- Repository and query ports are `ABC`s returning `Entity | DomainError`.
- Do not put a derived field on an entity just to expose it; read it through a query. `Router.vector_size` and `Router.max_context_length` are not stored: they are those of its first provider, `None` without providers, and every other provider must match them (`check_provider_to_create`, `check_provider`). `ModelQuery` computes the same in SQL.

## Imports

- `__init__.py` re-exports and imports of a sibling in the **same** directory: single-dot relative (`from ._x import X`). Everything else: absolute. Never `from ..x`.
- **A module inside a package never imports from its own package root**: import the defining module (`from api.infrastructure.http._httpproviderrequest import HttpProviderRequest`). The root is still initializing and the app fails to start. Do not reorder `__init__.py` instead: ruff re-sorts it.

---

## Schemas

- Every response has `object`: the singular resource name (`"role"`), or `"list"` for list wrappers. Never return a bare array.
- List wrappers (`*sResponse`) carry `total`, `offset`, `limit`, `data: list[<Noun>Response]`.
- Map with `Response.model_validate(entity, from_attributes=True)`, never a hand-written mapper. Declare differences on the field: `UnixTimestamp`, a `Literal` default for `object`, `Field(alias=...)`, nested schemas. Last resort `@model_validator(mode="before")` only when the response restructures the entity (`UsageResponse`). Rationale: `adr/2026-09-04-response-schema-mapping.md`.
- Responses always use the entity's `*_id` names; only request bodies may shorten (`CreateKeyBody.user`), and the endpoint expands them in the command.
- **Updates are full replacements**: `Update<Noun>Body` requires every persisted field, no `default=None` meaning "skip". `| None` only where `null` is a valid stored value (it then sets `null`). Lists replace; empty clears. The use case applies every field (`entity.with_x(command.x)`), never `if command.x is not None`. Write-only secrets (`password`) stay optional. Never reuse a `Create*Body`. Callers (playground, e2e) send the whole form state.
- **Timestamps**: Unix seconds `int` in the API; timezone-aware UTC `datetime` (`UtcDatetime`, `datetime.now(tz=UTC)`) in domain and Postgres. Convert at the boundary only (`@field_validator` on requests, `UnixTimestamp` on responses). Rationale: `adr/2026-08-27-datetime-handling.md`.

## Use case

One file per operation. **Return domain errors, never raise them.** Branch on results with `match`/`case`, not `isinstance`.

```python
@dataclass
class VerbNounCommand: ...


@dataclass
class VerbNounUseCaseSuccess:
    entity: Entity


type VerbNounUseCaseResult = VerbNounUseCaseSuccess | SomeError


class VerbNounUseCase:
    async def execute(self, command: VerbNounCommand) -> VerbNounUseCaseResult:
        match await self.repository.some_method(...):
            case Entity() as entity:
                return VerbNounUseCaseSuccess(entity=entity)
            case SomeError() as error:
                return error
```

- **Keep the business flow readable in `execute()`.** A step may be extracted if it returns `Value | Error` and `execute()` does the `match`. A helper that aborts on its own or hides a branch (`_sync_user` choosing create vs update) is wrong: from `execute()` alone you must see every path the request can take.
- Outside `execute()`: `__init__`, pure `@staticmethod` helpers reused several times (never module-level functions), and override points.
- **Step-down order**: a method is declared right after its first caller (reference: `api/use_cases/services/_providerrequestforwarder.py`).
- Override points: the `AuthSsoLoginUseCase` public hooks (`has_access`, `get_user_name`, `get_role_id`, `get_organization_id`, `get_plan_id`) are a documented operator contract — do not inline them, do not add new ones.
- A use case never calls `asyncio.sleep` or the `random` module: they come in through ports / an injected `random.Random`.

## Postgres session

Choose in the DI factory (`api/dependencies.py`); repositories just take `AsyncSession`.

| Factory                           | Use when                                                                                       |
|-----------------------------------|------------------------------------------------------------------------------------------------|
| `get_postgres_session`            | admin CRUD, auth login/SSO, bootstrap, `@with_lock`, multi-statement atomicity                 |
| `get_autocommit_postgres_session` | model-forward use cases and the `AccessController` lookups on their requests                   |

A transactional session would pin a pool connection during minutes of inference. Never mix both in one use case; never use `AutocommitSession` with `@with_lock` or `begin()` / `begin_nested()` / `stream()` / `connection()` (it raises `TransactionRequiredError`). Keep separate factories when admin CRUD reuses the repository (`_key_repository` vs `_authentication_key_repository`).

## Repository

- Pagination: `EntitiesPage["Entity"]`, `func.count().over().label("total")` + `fetch_page_with_total` (see `_postgreskeyrepository.py`).
- Map only **known** constraint names from `IntegrityError` to domain errors, and re-raise anything else. Do not add `begin_nested()` to recover.
- A rule checked on a router's providers is checked and written under `lock_and_get_router_by_id`.
- No `*` keyword-only separator on method signatures.

## Endpoint

Thin: build the command, call the use case, `match` the result, map errors to `*HTTPException`.

- Auth through `Security(AccessController(...))`. Declare `authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user)` only when the handler uses the user.
- Document errors with `responses=get_documentation_responses([...])`; sort params are `sort_by` / `sort_order`.
- `case RoleNotFoundError(id=role_id, name=name)` captures `None`s: pass the fields through, and map the ones the use case actually sets.
- Model-forward endpoints use `@cancel_on_disconnect` and declare `request: Request` plus the body as a parameter.
- Authorization: OpenFGA routes use a bare `AccessController()` and check in the use case; others use `only_admin=True`. **Never both on one route.**
  Exception: `/metrics` has no use case (the Prometheus instrumentator serves it), so its OpenFGA check runs in the `check_can_read_metrics` dependency after a bare `AccessController()` and raises the 403 itself.

## Model-forward and streaming

- Everything that can become an HTTP status (router, rate limits, provider selection, request formatting) runs **before** the stream generator is returned; after the first byte an error can only be yielded. The client returns preparation failures typed; it never decides a status.
- The use case yields SSE lines without separators; the endpoint frames them (`as_stream_chunks`).
- Only successful requests are saved to `usage` and charged on rate limits; Langfuse traces every request with the status the API answered. The use case never guesses a status.
- A response the provider reports as failed inside a 200 (`get_error()`) is relayed but neither saved nor charged; a stream that fails is billed, like a cut one.
- A cut stream is billed on the delivered tokens. Each generator level closes the next explicitly (`aclosing`); never rely on a finalizer.
- Usage saves and traces are logged on failure, never raised.
- Every model-forward use case gets a `ForwardScenario` in `test_autocommitsession.py` (two for a streaming one).
- A use case that can stream calls `ProviderRequestForwarder.forward_stream` with the endpoint's stream reader and sentinel; `execute()` branches on `command.stream`.

## OpenFGA

- A use case asks its domain port a business question (`can_create_organization(user_id)`) and returns a specific denial error mapped to 403. OpenFGA types (`AuthorizationObject`, relation enums, `RelationTuple`) stay in `api/infrastructure/openfga/`.
- Ports live next to the aggregate they protect; write methods are named after the business act, in pairs (`register_`/`unregister_`, `grant_`/`revoke_`), the second added only when needed.
- Creation and list permissions are checked on `platform:api`; actions on an existing object on that object.
- Relation writes happen after the Postgres row and before returning success, so a failure rolls back.
- Tuples that change together go in one `write_and_delete_relations` (atomic, at most 100 tuples, never split), not one `write_relation` per tuple; list an object's tuples with `read_relations`, not one `check` per row.
- Never fail open: an OpenFGA error raises, it never becomes `False`.
- `model.fga` changes in the same commit as the code reading it, with its checks in `model.fga.yaml`; validate with `fga model validate --file api/infrastructure/openfga/model.fga` and `fga model test --tests api/infrastructure/openfga/model.fga.yaml`.
- A new relation that existing rows must hold ships with a data migration in `api/infrastructure/openfga/migrations/` (idempotent, additive, frozen string constants, checked with `--dry-run`). See `adr/2026-11-20-openfga-data-migrations.md`.
- A data migration over a table that grows reads the existing tuples by object (`read_subjects`) and writes the missing ones by 100 (`write_subjects`), never one `check` and one `write` per row: m003 took ~30 s for 16,000 users, ~2 s batched.

## Error handling

Domain errors are returned and mapped to HTTP exceptions in `endpoints/exceptions.py`. **Never wrap a use case in `try` / `except Exception`**: `RequestLogMiddleware` logs, reports to Sentry and answers 500. Context the middleware cannot know goes on `RequestContext` (like `router_name`).

---

## Tests

Each layer tests **its** responsibility; do not replay use-case branches over HTTP.

| Layer                  | Path                                                              | Tests                                                         |
|------------------------|-------------------------------------------------------------------|---------------------------------------------------------------|
| Unit use case          | `api/tests/unit/use_case/<area>/test_<usecase>.py`                | every distinct `execute()` branch, calls and payloads         |
| Unit domain            | `api/tests/unit/domain/<domain>/test_<domain>entities.py`         | entity methods                                                |
| Integration endpoint   | `api/tests/integration/endpoints/.../test_<action>_<resource>.py` | happy path, auth 401/403, one row per mapped domain error, pre-use-case guards |
| Integration repository | `api/tests/integration/postgres/`                                 | persist/read, new columns on create and update, known `IntegrityError` mappings |
| Migrations             | `api/tests/integration/alembic/test_migrations.py`                | a new table needs a row in the seed                           |
| Model-forward pool     | `api/tests/integration/postgres/test_autocommitsession.py`        | one `ForwardScenario` per model-forward use case              |
| HTTP adapter           | `api/tests/integration/http/test_<adapter>.py`                    | each distinct status / network branch (`respx`)               |

An infrastructure adapter has no unit test: its integration test covers it, and a unit test asserting which relation or call it makes only repeats the code. Exception: a branch the integration test cannot reproduce (a race, a server error), and only that branch (`test_openfgabootstrapauthorization.py`).

Mirror an existing test for the same verb (`test_get_roles.py`, `test_create_key.py`, `test_create_user.py`).

- Every test directory has an empty `__init__.py` (same-named files collide otherwise).
- Names: `test_should_<behavior>_when_<condition>`. Mocks and mock fixtures are prefixed `mock_`. Bodies use `# Arrange` / `# Act` / `# Assert`.
- An endpoint test file has one class per kind of test: `Test<Action><Resource>` runs the whole stack (happy path, auth), `Test<Action><Resource>ErrorMapping` and `Test<Action><Resource><Translation>` double the use case to test how the endpoint maps its result and builds its command (`test_update_router_provider.py`).
- Async integration tests: `@pytest.mark.asyncio(loop_scope="session")`.
- **Unit port doubles are `create_autospec(Port, instance=True, spec_set=True)` on the domain port**, never bare `MagicMock()` / `AsyncMock()`, never an infrastructure adapter. If the spec rejects a call, fix the call. Never `patch` or `monkeypatch` a use case test. Reference: `api/tests/unit/use_case/services/test_providerrequestforwarder.py`.
- Mock tokenizers with `side_effect = lambda texts: len(texts)`, never a constant `return_value` (empty `texts` must give `0`).
- Do not test: unused constructor arguments, 500s, generic Pydantic 422s, extra HTTP-exception constructor variants, identical error-propagation arms more than once.
- Never mock the Langfuse SDK: use `InMemorySpanExporter` + `respx` (`test_langfuserequesttracer.py`).
- Integration fixtures drop every table and flush Redis: **never point `TEST_POSTGRES_URL` / `TEST_REDIS_URL` at a database holding data.** Under `pytest -n`, a test reading server-wide state scopes it to its worker's database.
- Pass IDs from a fixture to a DI override by closure, never through a module-level dict.

```bash
uv run pytest api/tests/unit/
uv run pytest api/tests/integration/endpoints/...
uv run pytest api/tests/integration/postgres/
```

---

## Principles

1. Smallest correct diff; no unrelated cleanup.
2. Names reveal intent; comment only a *why* the code cannot show.
3. YAGNI. Extract a shared helper only when the pattern already exists in more than one place.
4. Leave touched code aligned with this file, within the scope of the change.
5. Fail explicitly: return known domain errors, re-raise unknown failures.
6. `AGENTS.md` is the source of truth for conventions. Keep a convention here in the same change that introduces or replaces it. Keep rules here; put a non-obvious *why* as a comment where the code is, and do not inventory what the code shows.
