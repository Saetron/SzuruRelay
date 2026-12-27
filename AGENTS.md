# AGENTS.md — Contributor & AI Agent Guide for SzuruRelay

## 1. Project Overview & Architecture

**SzuruRelay** is a high-performance, asynchronous API translation proxy written in Python (**FastAPI + Uvicorn + HTTPX + orjson**). It translates Danbooru REST API requests into Szurubooru REST API calls and converts responses back into Danbooru-compatible formats.

This allows third-party Danbooru client applications (such as **AnimeBoxes** on iOS, **Boorusama** on Android/Desktop, and **BooruHub / Flexbooru** on Android) to connect directly to personal or self-hosted Szurubooru instances.

### Key Capabilities
- **FastAPI Asynchronous Architecture**: Fully non-blocking async request pipeline utilizing Starlette and `httpx.AsyncClient` with connection pooling and optional HTTP/2.
- **Fast Serialization, GZip & Caching**: `orjson`-backed `FastJSONResponse` (with stdlib fallback), selective GZip compression (bypassing media routes), Szurubooru `fields=` projection, and LRU TTL caching for counts/tags/autocomplete.
- **Query & Filter Translation**: Translates Danbooru query syntax (ratings, orders, numeric ranges, filetypes, favorites, uploaders, no-op statuses) and cursor pagination (`b<id>` / `a<id>`) into Szurubooru syntax.
- **Model Normalization**: Maps Szurubooru posts, categories, tags, and user profiles into standard Danbooru JSON formats.
- **Media Reverse-Proxy**: Optional streaming reverse-proxy with `GET`/`HEAD`, HTTP byte-range (`Range: bytes=...`, HTTP 206), conditional caching (`304 Not Modified`), 64 KB chunks, and safe path encoding.
- **Dual Configuration**: 12-Factor environment variables with fallback to `config.ini`.
- **Production ASGI**: Multi-arch (`linux/amd64`, `linux/arm64`) non-root container powered by Uvicorn.

---

## 2. Repository Layout

```
SzuruRelay/
├── .github/
│   ├── dependabot.yml          # Grouped weekly Dependabot updates
│   └── workflows/
│       ├── ci.yml              # PR & push CI (ruff + pytest on Python 3.11 & 3.15)
│       └── docker-build.yml    # Manual multi-arch GHCR build & GitHub Release workflow
├── app.py                      # Application factory (create_app), SelectiveGZipMiddleware, /health
├── config.py                   # Configuration management (environment variables & config.ini)
├── config_.ini                 # Template INI configuration file
├── Dockerfile                  # Non-root production container (Python 3.15-slim, Uvicorn)
├── docker-compose.yml          # Docker Compose configuration sample
├── pyproject.toml              # Pytest and Ruff configuration
├── requirements.txt            # Runtime Python dependencies
├── requirements-dev.txt        # Development/test/lint dependencies (includes requirements.txt)
├── VERSION                     # Semantic version tracking file
├── CHANGELOG.md                # Project version history and change logs
├── models/
│   └── converters.py           # Converters for posts, tags, users, ratings, and categories
├── routes/
│   ├── __init__.py             # Route package marker
│   ├── admin.py                # Admin endpoints (/admin/timing/*) with optional ADMIN_TOKEN
│   ├── favorites.py            # Favorites & votes (batched /favorites.json, /post_votes.json)
│   ├── posts.py                # Post searches, cursor pagination, counts (/posts.json, /counts/posts.json)
│   ├── proxy.py                # Media streaming proxy (GET/HEAD, Range, 304)
│   ├── tags.py                 # Cached tag search and autocomplete (/tags.json, /autocomplete.json)
│   └── users.py                # User profiles (/users.json, /profile.json)
├── services/
│   ├── auth.py                 # Authentication extraction & Basic Auth conversion
│   ├── cache.py                # Zero-dependency LRU TTLCache
│   ├── http_client.py          # Shared async HTTP client (connection pooling, optional HTTP/2)
│   ├── json_utils.py           # orjson-accelerated JSON response & parser with stdlib fallback
│   ├── timing.py               # Request performance profiling and timing logs
│   └── url_helper.py           # Media URL construction (reverse proxy vs direct URL)
├── tests/
│   ├── test_converters.py      # Unit tests for data conversions
│   ├── test_routes.py          # Integration tests for FastAPI endpoints, proxy, cache, and auth
│   └── test_utils.py           # Unit tests for query parsing, ranges, cache, and tags
└── utils.py                    # Query parsing, rating conversion, tag utilities
```

---

## 3. Core API Translation & Specifications

### 3.1 Search Query Syntax Translation (`utils.py:parse_query`)

| Danbooru Syntax | Szurubooru Translated Syntax | Description |
|---|---|---|
| `rating:s`, `rating:safe`, `rating:g` | `safety:safe` | Safe rating |
| `rating:q`, `rating:questionable`, `rating:sensitive` | `safety:sketchy` | Questionable / Sketchy rating |
| `rating:e`, `rating:explicit`, `rating:unsafe` | `safety:unsafe` | Explicit rating |
| `-rating:e` | `-safety:unsafe` | Negation operator preserved |
| `order:score`, `order:score_desc` | `sort:score` | Order by score descending |
| `order:score_asc` | `sort:score-asc` | Order by score ascending |
| `order:favcount`, `order:fav` | `sort:favs` | Order by favorite count descending |
| `order:favcount_asc`, `order:fav_asc` | `sort:favs-asc` | Order by favorite count ascending |
| `order:id`, `order:id_desc` | `sort:id` | Order by post ID descending |
| `order:id_asc` | `sort:id-asc` | Order by post ID ascending |
| `order:random`, `order:rank` | `sort:random` | Random post order |
| `order:tagcount`, `order:tag_count` | `sort:tag-count` | Order by tag count descending |
| `order:tagcount_asc`, `order:tag_count_asc` | `sort:tag-count-asc` | Order by tag count ascending |
| `order:date` | `sort:creation-date` | Order by creation date descending |
| `order:date_asc` | `sort:creation-date-asc` | Order by creation date ascending |
| `score:>10`, `score:>=10`, `score:<5`, `score:<=5` | `score:11..`, `score:10..`, `score:..4`, `score:..5` | Score range filter |
| `favcount:>5`, `fav_count:>=2` | `fav-count:6..`, `fav-count:2..` | Favorite count range filter |
| `tagcount:>=3`, `tag_count:<=10` | `tag-count:3..`, `tag-count:..10` | Tag count range filter |
| `id:>100` | `id:101..` | Post ID range filter |
| `filetype:mp4`/`webm`/`mov`/`avi`/`mkv`, `ext:...` | `type:video` | Video filter |
| `filetype:gif` | `type:animation` | Animation filter |
| `filetype:swf` | `type:flash` | Flash filter |
| `filetype:jpg`/`jpeg`/`png`/`webp`/`bmp` | `type:image` | Image filter |
| `status:any`, `status:all`, `status:active` | *(stripped)* | Danbooru-only no-op status filter |
| `ordfav:<username>` | `fav:<username>` | Posts favorited by user |
| `uploader:<username>` | `user:<username>` | Posts uploaded by user |

Cursor pagination on `/posts.json`: `page=b<id>` appends `id:..<id-1>` (`offset=0`); `page=a<id>` appends `id:<id+1>..` (`offset=0`).

### 3.2 Tag Category Mapping (`models/converters.py`)

| Category Name | Danbooru Category ID | Szurubooru Category |
|---|---|---|
| `general`, `default` | `0` | General |
| `artist` | `1` | Artist |
| `copyright`, `series` | `3` | Series / Copyright |
| `character` | `4` | Character |
| `meta` | `5` | Meta |

### 3.3 User Rank Mapping (`models/converters.py`)

| Szurubooru Rank | Danbooru Level | Level String |
|---|---|---|
| `anonymous` | `0` | Anonymous |
| `restricted` | `10` | Restricted |
| `regular` | `20` | Member |
| `power` | `30` | Gold |
| `moderator` | `40` | Moderator |
| `administrator` | `50` | Admin |

### 3.4 Authentication Mechanism (`services/auth.py`)

Danbooru clients provide credentials through:
1. `Authorization: Basic base64(login:api_key)`
2. `Authorization: Token base64(login:api_key)`
3. Query parameters (`?login=...&api_key=...` or `?user=...&password=...`)
4. Form body or JSON body parameters.

Szurubooru requires HTTP Basic Auth: `Authorization: Basic base64(username:password_or_token)`. `services/auth.py` standardizes all incoming methods and sends the appropriate HTTP Basic Auth header upstream.

---

## 4. Configuration Reference

Configuration is managed in `config.py` using cascading priority: **Environment Variables** take precedence, followed by `config.ini` (under `[API]`), falling back to built-in defaults.

| Environment Variable | INI Key (`[API]`) | Default | Description |
|---|---|---|---|
| `SZURUBOORU_URL` | `backend_url` | `http://127.0.0.1:8080/` | Base URL of Szurubooru instance |
| `PORT` | `port` | `9000` | Port for the SzuruRelay proxy (also honored in Docker) |
| `WORKERS` | — | `2` | Uvicorn worker process count in Docker |
| `REVERSE_PROXY_MODE` | `reverse_proxy_mode` | `false` | When `true`, media URLs point back to this proxy for streaming |
| `DOMAIN_URL` | `domain_url` | `""` | Custom domain if not reverse proxying (falls back to `SZURUBOORU_URL`) |
| `CACHE_TTL` | `cache_ttl` | `30` | In-memory LRU TTL cache seconds for counts/tags/autocomplete (`0` disables) |
| `ADMIN_TOKEN` | `admin_token` | `""` | Optional token required for `/admin/timing/*` (`X-Admin-Token` or `Bearer`) |
| `ENABLE_TIMING_LOGS` | `enable_timing_logs` | `false` | Logs performance timing metrics for profiling |
| `DEBUG` | `debug` | `false` | Enables debug mode (development only) |

---

## 5. Development & Testing Commands

### Setup Virtual Environment
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

### Linting & Running Tests
All tests are implemented with `pytest` and `pytest-asyncio`:
```bash
ruff check .
pytest
```

Run specific test modules:
```bash
pytest tests/test_utils.py
pytest tests/test_converters.py
pytest tests/test_routes.py
```

### Running the Application

**Development Server:**
```bash
python app.py
```

**Production ASGI Server (Uvicorn):**
```bash
uvicorn app:app --host 0.0.0.0 --port 9000 --workers 2
```

**Docker Build & Run:**
```bash
docker build -t szuru-relay .
docker run -p 9000:9000 -e SZURUBOORU_URL=http://host.docker.internal:8080/ szuru-relay
```

---

## 6. Release & CI/CD Pipeline

- **Continuous Integration ([`.github/workflows/ci.yml`](.github/workflows/ci.yml))**: Runs on pushes and pull requests to `main`, executing `ruff check .` and `pytest -v` on Python `3.11` and `3.15`.
- **Dependabot ([`.github/dependabot.yml`](.github/dependabot.yml))**: Groups weekly `pip` and `github-actions` updates to prevent adjacent-line conflicts.
- **Release & Container Pipeline ([`.github/workflows/docker-build.yml`](.github/workflows/docker-build.yml))**:
  - **Trigger**: Manual trigger only via `workflow_dispatch`.
  - **Workflow Steps**:
    1. Checks out repository with full git history (`fetch-depth: 0`).
    2. Sets up Python `3.15`, installs `requirements-dev.txt`, runs `ruff check .` and `pytest`.
    3. Reads the release version directly from `VERSION` (fails if missing or empty; no auto-bumping or committing).
    4. Creates and pushes git tag `vX.Y.Z` if it does not already exist.
    5. Builds multi-arch Docker image (`linux/amd64,linux/arm64`) and pushes to GitHub Container Registry (`ghcr.io/${{ github.repository }}`).
    6. Tags Docker images with `:latest`, `:X.Y.Z`, and semver patterns.
    7. Creates a GitHub Release for `vX.Y.Z` using the matching `CHANGELOG.md` section (falling back to auto-generated release notes) if a release for that tag does not already exist.

---

## 7. Guidelines for AI Agents & Contributors

1. **Client Compatibility is Paramount**:
   - Do not alter the Danbooru JSON response schema without verifying that mobile clients (AnimeBoxes, Boorusama, Flexbooru) support the change.
   - Return sensible defaults (e.g. empty lists or anonymous user structures) rather than raising unhandled exceptions or returning HTTP 500 when upstream fields are missing.
   - Ensure path parameters like `/posts/{post_id}` gracefully accept both `/posts/123.json` and `/posts/123`.

2. **Security & Proxy Boundaries**:
   - In `routes/proxy.py`, always ensure path traversal sequences (`..`) and malicious character sequences are rejected with HTTP 403/404.
   - Never log or expose raw passwords, API keys, or Basic Auth secrets in logs or error traces.

3. **Modifying Converters or Parsing**:
   - Any modifications to `models/converters.py` or `utils.py` must be accompanied by new or updated unit tests in `tests/test_converters.py` or `tests/test_utils.py`.
   - Ensure all `pytest` suites pass before finalizing commits.

4. **FastAPI Router Architecture**:
   - Keep route endpoints in their corresponding `routes/*.py` `APIRouter` instances.
   - Keep translation logic in `models/converters.py` and helper functions in `services/` or `utils.py`.
   - Register any new routers inside `create_app()` in `app.py`.
   - Use `services.http_client.get_http_client()` for upstream asynchronous HTTP communication and `services.json_utils.FastJSONResponse` for JSON responses.

5. **Changelog Maintenance**:
   - **Always update [`CHANGELOG.md`](CHANGELOG.md)** for every change (features, bug fixes, breaking changes, refactors, dependency/Dependabot updates, CI/workflow updates, and releases) following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) standards and Semantic Versioning.
   - Record ongoing work under `## [Unreleased]` (`Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security`), and move entries into a dated `## [X.Y.Z] - YYYY-MM-DD` section whenever bumping `VERSION`.

6. **GitHub Releases on New Version Container Builds**:
   - **Always create a GitHub Release** (`vX.Y.Z`) whenever a new version container image is built and published, populated with the corresponding `CHANGELOG.md` notes.
   - `.github/workflows/docker-build.yml` automates this step after pushing the container image to GHCR; if a release tag or container build is ever published manually, also create the matching GitHub Release via `gh release create`.
