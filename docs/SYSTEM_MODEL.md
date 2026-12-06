# SYSTEM MODEL

## Architecture

PromptLab is an internal REST API that lets AI engineers store, organize and search prompt templates, grouped into collections. It is a single **Python** service built with **FastAPI** and **Pydantic v2**, served by **Uvicorn**, with all data held in memory.

### Files and responsibilities

| File | Responsibility |
|------|----------------|
| `backend/main.py` | Entry script. Runs `uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)`. Must be run from `backend/` so `main:app` resolves. |
| `backend/app/__init__.py` | Defines `__version__ = "0.1.0"`, returned by `/health` and used as the FastAPI app version. |
| `backend/app/api.py` | Creates the `FastAPI` app, adds `CORSMiddleware` (all origins, methods and headers, with credentials), and defines all 11 route handlers. Validates collection references and performs the cascade delete. |
| `backend/app/models.py` | Pydantic request, response and entity models. `generate_id()` creates IDs with `uuid4()`; `get_current_time()` creates timestamps with `datetime.utcnow()`. |
| `backend/app/storage.py` | `Storage` class holding two dictionaries, plus one global instance `storage = Storage()` shared by every request. |
| `backend/app/utils.py` | List helpers called by `list_prompts`: `sort_prompts_by_date`, `filter_prompts_by_collection`, `search_prompts`. Also defines `validate_prompt_content` and `extract_variables`, which no route calls. |
| `backend/tests/` | `conftest.py` provides a `TestClient` and calls `storage.clear()` before and after each test; `test_api.py` holds the API tests. |

### Layer dependencies

```
main.py
   └── app/api.py  (routes, CORS, validation of collection references)
          ├── app/models.py   (Pydantic models, ID and timestamp generation)
          ├── app/storage.py  (in-memory dicts)  ──> app/models.py
          └── app/utils.py    (sort / filter / search) ──> app/models.py
```

`storage.py` and `utils.py` import only `models.py`. All business rules (404s, 400 for unknown collections, cascade delete) live in `api.py`, not in storage.

## Entry Points

`api.py` exposes 11 routes. Any request body or parameter that fails Pydantic validation returns **422**.

| HTTP Method | Path | Handler | Input | Response Model | Status Codes | Purpose |
|---|---|---|---|---|---|---|
| GET | `/health` | `health_check` | None | `HealthResponse` | 200 | Returns `status="healthy"` and the app version. |
| GET | `/prompts` | `list_prompts` | Query: `collection_id` (optional), `search` (optional) | `PromptList` | 200 | Lists prompts, optionally filtered by collection and/or search text, sorted newest first. |
| GET | `/prompts/{prompt_id}` | `get_prompt` | Path: `prompt_id` | `Prompt` | 200, 404 | Returns one prompt; 404 if the ID does not exist. |
| POST | `/prompts` | `create_prompt` | Body: `PromptCreate` | `Prompt` | 201, 400, 422 | Creates a prompt; 400 if `collection_id` refers to a collection that does not exist. |
| PUT | `/prompts/{prompt_id}` | `update_prompt` | Path: `prompt_id`; Body: `PromptUpdate` | `Prompt` | 200, 400, 404, 422 | Full replacement of a prompt's editable fields; keeps `id` and `created_at`, sets a new `updated_at`. |
| PATCH | `/prompts/{prompt_id}` | `partial_update_prompt` | Path: `prompt_id`; Body: `PromptPatch` (all fields optional) | `Prompt` | 200, 400, 404, 422 | Updates only the fields sent; sets a new `updated_at`. 422 if `title` or `content` is sent as null. |
| DELETE | `/prompts/{prompt_id}` | `delete_prompt` | Path: `prompt_id` | None | 204, 404 | Deletes one prompt. |
| GET | `/collections` | `list_collections` | None | `CollectionList` | 200 | Lists all collections (no sorting or filtering). |
| GET | `/collections/{collection_id}` | `get_collection` | Path: `collection_id` | `Collection` | 200, 404 | Returns one collection. |
| POST | `/collections` | `create_collection` | Body: `CollectionCreate` | `Collection` | 201, 422 | Creates a collection. |
| DELETE | `/collections/{collection_id}` | `delete_collection` | Path: `collection_id` | None | 204, 404 | Deletes a collection and every prompt whose `collection_id` matches it. |

## Data Flow

Every request follows the same path: **Client → FastAPI routing and Pydantic validation → handler in `api.py` → global `storage` instance → Pydantic response model → JSON response**.

### Creating a prompt (POST /prompts)

1. The client sends JSON to `/prompts`.
2. FastAPI validates the body against `PromptCreate` (`title` 1–200 chars, `content` ≥1 char, `description` ≤500 chars). A failure returns **422** before the handler runs.
3. `create_prompt()` checks `collection_id`: if it is set, it calls `storage.get_collection()`; if that returns `None`, it raises **400 "Collection not found"**.
4. `Prompt(**prompt_data.model_dump())` builds the entity, generating `id` with `uuid4()` and `created_at`/`updated_at` with `datetime.utcnow()`.
5. `storage.create_prompt(prompt)` stores it in `_prompts[prompt.id]` and returns it.
6. FastAPI serializes it with the `Prompt` response model and returns **201**.

### Retrieving a prompt by ID (GET /prompts/{prompt_id})

1. The client requests `/prompts/{prompt_id}`.
2. `get_prompt()` calls `storage.get_prompt(prompt_id)`, which uses `dict.get()` and returns the `Prompt` or `None`.
3. If the result is `None`, the handler raises **404 "Prompt not found"**.
4. Otherwise the prompt is returned with **200**.

### Listing prompts (GET /prompts)

1. `list_prompts()` calls `storage.get_all_prompts()` (a list of every stored prompt).
2. If `collection_id` is given, `filter_prompts_by_collection()` keeps matching prompts.
3. If `search` is given, `search_prompts()` keeps prompts whose **title or description** contains the text (case-insensitive). Prompt `content` is not searched.
4. `sort_prompts_by_date(prompts, descending=True)` sorts by `created_at`, newest first.
5. The handler returns `PromptList(prompts=..., total=len(prompts))` with **200**.

### Partially updating a prompt (PATCH /prompts/{prompt_id})

1. FastAPI validates the body against `PromptPatch`, where every field is optional.
2. `partial_update_prompt()` calls `storage.get_prompt()`; `None` → **404**.
3. `prompt_data.model_dump(exclude_unset=True)` keeps only the fields the client sent.
4. If `title` or `content` was sent as `null` → **422**.
5. If `collection_id` was sent and `storage.get_collection()` returns `None` → **400**.
6. `existing.model_copy(update={**updates, "updated_at": get_current_time()})` builds the new prompt, keeping `id`, `created_at` and every field not sent.
7. `storage.update_prompt()` replaces the stored entry; the result is returned with **200**.

PUT follows the same steps but validates against `PromptUpdate`, so `title` and `content` are required and every editable field is replaced.

### Deleting a collection (DELETE /collections/{collection_id})

1. `delete_collection()` calls `storage.delete_collection()`; `False` → **404**.
2. It then calls `storage.get_prompts_by_collection(collection_id)` and deletes each returned prompt with `storage.delete_prompt()`.
3. Returns **204** with no body.

## Models and Relationships

### Prompt models

| Model | Used by | Fields |
|---|---|---|
| `PromptBase` | Base class | `title`: str, required, 1–200 chars · `content`: str, required, ≥1 char · `description`: str, optional, ≤500 chars · `collection_id`: str, optional |
| `PromptCreate` | POST `/prompts` | Same as `PromptBase` |
| `PromptUpdate` | PUT `/prompts/{id}` | Same as `PromptBase`; `title` and `content` are required because PUT is a full replacement |
| `PromptPatch` | PATCH `/prompts/{id}` | `title`, `content`, `description`, `collection_id`, all optional, with the same length rules when present |
| `Prompt` | Stored entity and response | `PromptBase` fields plus `id` (uuid4 string), `created_at`, `updated_at` (UTC datetimes) |

### Collection models

| Model | Used by | Fields |
|---|---|---|
| `CollectionBase` | Base class | `name`: str, required, 1–100 chars · `description`: str, optional, ≤500 chars |
| `CollectionCreate` | POST `/collections` | Same as `CollectionBase` |
| `CollectionPatch` | Not used by any route | Optional `name` and `description` |
| `Collection` | Stored entity and response | `CollectionBase` fields plus `id` and `created_at`. There is **no** `updated_at`. |

### Response models

- `PromptList`: `prompts: List[Prompt]`, `total: int`
- `CollectionList`: `collections: List[Collection]`, `total: int`
- `HealthResponse`: `status: str`, `version: str`

### Relationship

- **Type:** One-to-many. A `Collection` can hold many prompts; a `Prompt` belongs to at most one collection through its optional `collection_id`.
- **How it is stored:** Only on the prompt side, as a plain string ID. Collections keep no list of their prompts; `storage.get_prompts_by_collection()` finds them by scanning every prompt.
- **How it is enforced (in `api.py`, not in storage):**
  - POST, PUT and PATCH return **400** if `collection_id` names a collection that does not exist.
  - `delete_collection` cascades: it deletes every prompt in the collection, so no prompt is left pointing at a deleted collection.

## Storage Layer

`storage.py` defines a `Storage` class with two dictionaries keyed by ID: `_prompts: Dict[str, Prompt]` and `_collections: Dict[str, Collection]`. A single module-level instance, `storage = Storage()`, is imported by `api.py` and `tests/conftest.py`, so all requests share the same data.

### Operations

| Method | Behavior |
|---|---|
| `create_prompt(prompt)` / `create_collection(collection)` | Stores the object under its `id` and returns it. |
| `get_prompt(id)` / `get_collection(id)` | Returns the object, or `None` if the ID is missing. |
| `get_all_prompts()` / `get_all_collections()` | Returns a new list of all stored objects (insertion order). |
| `update_prompt(id, prompt)` | Replaces the stored prompt and returns it; returns `None` if the ID is missing. There is no collection update method. |
| `delete_prompt(id)` / `delete_collection(id)` | Removes the object and returns `True`, or returns `False` if it was missing. |
| `get_prompts_by_collection(collection_id)` | Returns every prompt whose `collection_id` matches, by scanning all prompts (O(n)). |
| `clear()` | Empties both dictionaries; used by the test fixture to isolate tests. |

### Limitations

| Limitation | Consequence | Realistic fix |
|---|---|---|
| **Persistence** | All prompts and collections are lost whenever the server restarts, including each auto-reload during development. | Replace `Storage` with SQLite or PostgreSQL behind the same method signatures. |
| **Concurrency** | No locks. Running with multiple Uvicorn workers gives each process its own separate copy of the data. | Use a database, or add a lock for single-process use. |
| **Scalability** | Memory grows with every record, and listing, filtering, searching and collection lookups scan every prompt on each request. | Database indexes on `collection_id` and `created_at`; pagination on list routes. |
| **Querying** | No pagination, no field selection, search covers only title and description, and collections cannot be sorted or filtered. | Add `limit`/`offset` and push filtering into database queries. |
| **Data integrity** | Storage enforces nothing; the routes do. The cascade delete is not atomic: the collection is removed first, then its prompts one at a time, so a failure partway leaves orphaned prompts. | Foreign key with `ON DELETE CASCADE` in a database transaction. |

## External Dependencies

All Python packages are listed in `backend/requirements.txt`.

| Dependency | Version | Category | Used In | Purpose |
|---|---|---|---|---|
| Python | 3.10+ | Runtime | Whole project | Language runtime (per README). |
| FastAPI | 0.109.0 | Runtime | `api.py`, tests | Web framework: routing, request validation, OpenAPI docs, `HTTPException`, `TestClient`. |
| Starlette | Installed with FastAPI | Runtime | `api.py` | Provides `CORSMiddleware` (imported via `fastapi.middleware.cors`). |
| Uvicorn | 0.27.0 | Runtime | `main.py` | ASGI server that runs the app on 127.0.0.1:8000. |
| Pydantic | >=2.10 (unpinned) | Runtime | `models.py`, plus types in `api.py`, `storage.py`, `utils.py` | Model definitions, field validation, `model_dump`, `model_copy`. |
| pytest | 7.4.4 | Test | `tests/` | Test runner and fixtures. |
| pytest-cov | 4.1.0 | Test | Command line (`--cov=app`) | Coverage reporting. Not imported in code. |
| httpx | 0.26.0 | Test | `tests/` (indirectly) | Required by `fastapi.testclient.TestClient`, which sends requests to the app in tests. |

**Standard library:** `uuid` (IDs), `datetime` (timestamps), `typing`, `re` (`extract_variables`).

**Configuration:** No environment variables are read. Host, port and reload are hard-coded in `main.py`. `config.yaml` exists at the repository root, but no code loads it.

**Run locally:**

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
cd backend
python main.py                   # API at http://127.0.0.1:8000, docs at /docs
pytest tests/ -v                 # run tests
```

## Context Strategy

For each stage of exploration, I chose between whole-repository context and file-level context based on how large the relevant code was and how tightly it was coupled to other files. The contexts below match the entries in `docs/prompt-log.md`. Line counts are the current file sizes.

| Stage (prompt-log entry) | Context given | Size | Coupling | Reason |
|---|---|---|---|---|
| Architecture, pass 1 (Entry 1) | Whole repository | ~1,090 lines of Python plus docs and config | Every module connects through `main.py → api.py` | I needed the full picture once to identify which files make up the service. The output was generic, so I narrowed the context for a second pass. |
| Architecture, pass 2 (Entry 1) | `main.py`, `api.py`, `storage.py`, `models.py` | ~740 lines | `main` imports `api`, which imports `models` and `storage` | These four files define how the app is wired together. Tests, docs and config added noise without explaining the structure. |
| Entry Points (Entry 2) | `api.py` | 333 lines | All route decorators are in this one file | Self-contained. Whole-repo context would not add any routes and would dilute the output. |
| Data Flow (Entry 3) | `api.py`, `models.py`, `storage.py` | ~720 lines | A request crosses all three: validation in `models`, logic in `api`, persistence in `storage` | One file could not show the full route-to-storage path, and the whole repository was more than needed. |
| Models and Relationships (Entry 4) | `models.py` | 199 lines | Imports nothing else from the app | All model and field definitions are self-contained in this file. |
| Storage Layer (Entry 5) | `storage.py` | 192 lines | Imports only `models.py` | The full storage implementation and its limits are visible in one small file. |
| External Dependencies (Entry 6) | `requirements.txt`, `main.py`, `README.md` | 6 + 11 + 122 lines | No business logic | Small files that list the packages, the run command and the runtime version. |

The whole repository was useful only for the first architecture pass, where it produced a broad but generic overview. Narrowing to the four wiring files gave a more specific result. Self-contained modules got single-file context, and Data Flow got exactly the three files on the request path. After the bugs were fixed and PATCH was added, I checked this document line by line against `api.py`, `models.py` and `storage.py`, because the earlier draft still described the old code (no PATCH route, orphaned prompts on collection delete, httpx listed as unused).
