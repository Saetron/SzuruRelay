# SzuruRelay

<p align="center">
  <a href="https://joinup.ec.europa.eu/collection/eupl/eupl-text-eupl-12"><img src="https://img.shields.io/badge/License-EUPL%201.2-blue.svg" alt="License: EUPL 1.2"/></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg?logo=python&logoColor=white" alt="Python 3.11+"/></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0.168%2B-009688.svg?logo=fastapi&logoColor=white" alt="FastAPI"/></a>
  <a href="https://github.com/Saetron/SzuruRelay/pkgs/container/szururelay"><img src="https://img.shields.io/badge/Docker-GHCR%20(amd64%20%7C%20arm64)-2496ED.svg?logo=docker&logoColor=white" alt="Docker Container"/></a>
</p>

**SzuruRelay** is a high-performance, asynchronous translation proxy powered by **FastAPI**, **Uvicorn**, **HTTPX** (with optional HTTP/2), and **orjson**. It seamlessly translates Danbooru REST API requests into Szurubooru REST API calls and reformats responses on the fly into standard Danbooru JSON structures.

This enables popular third-party Danbooru mobile and desktop applications to connect directly to your personal or self-hosted [Szurubooru](https://github.com/rr-/szurubooru) instance without requiring custom client modifications.

---

## Architecture Overview

```
┌──────────────────────────────────────────────┐
│ Third-Party Danbooru Clients                │
│ (AnimeBoxes iOS, Boorusama, Flexbooru, etc.) │
└──────────────────────┬───────────────────────┘
                       │ Danbooru API Requests (/posts.json, /tags.json, /profile.json)
                       ▼
┌──────────────────────────────────────────────┐
│ SzuruRelay (FastAPI + ASGI + HTTPX + orjson) │
│ • Query Syntax Translation & Cursor Paging   │
│ • Model Normalization (Posts, Tags, Users)   │
│ • TTL Cache & Selective GZip Compression     │
│ • Streaming Media Proxy (Range / HEAD / 304) │
└──────────────────────┬───────────────────────┘
                       │ Szurubooru API Requests (/api/posts, Basic Auth)
                       ▼
┌──────────────────────────────────────────────┐
│ Szurubooru Backend Instance                  │
└──────────────────────────────────────────────┘
```

---

## Features

- **Asynchronous & High Performance**:
  - Built on FastAPI, Starlette, and HTTPX connection pooling (with HTTP/2 multiplexing via `httpx[http2]`).
  - Fast JSON serialization/parsing via `orjson` (`ORJSONResponse`) with automatic fallback to stdlib `json`.
  - Selective GZip compression for API JSON responses (bypassing binary media streams).
  - Szurubooru `fields=` projection and batched `/favorites.json` lookups to avoid N+1 requests.
  - Built-in in-memory LRU TTL cache (`CACHE_TTL`) for tag autocomplete, tag search, and post counts.
- **Full Danbooru Query Syntax & Cursor Pagination**:
  - **Ratings**: `rating:s`, `rating:safe`, `rating:q`, `rating:questionable`, `rating:e`, `rating:explicit`, and negated queries (`-rating:e`).
  - **Sorting / Orders**: `order:score`, `order:score_asc`, `order:favcount`, `order:favcount_asc`, `order:id`, `order:id_asc`, `order:random`, `order:tagcount`, `order:tagcount_asc`, `order:date`, `order:date_asc`.
  - **Ranges & Filters**: `score:>10`, `favcount:>=5`, `tagcount:<=10`, `id:>100`, `filetype:mp4`/`gif`/`png`, `ordfav:<username>`, `uploader:<username>`, and stripping of Danbooru-only `status:any`/`all`/`active`.
  - **Cursor Pagination**: Supports Danbooru v2 `page=b<id>` (before ID) and `page=a<id>` (after ID) cursors for duplicate-free infinite scroll.
- **Danbooru Response Normalization**: Maps post entities, tag strings by category (`general`, `artist`, `copyright`/`series`, `character`, `meta`), user accounts, and vote statistics.
- **Media Reverse-Proxy Streaming**:
  - `GET` and `HEAD` support with HTTP Range streaming (`Range: bytes=...`, HTTP 206 Partial Content) and conditional caching (`If-None-Match` / `If-Modified-Since` → `304 Not Modified`).
  - 64 KB async streaming chunks with guaranteed upstream connection cleanup on disconnect.
  - Path-traversal protection (including URL-encoded traversal), safe path segment encoding, and automatic MIME negotiation.
- **Flexible Media Modes**:
  - **Reverse-Proxy Mode (`REVERSE_PROXY_MODE=true`)**: Media streams directly through SzuruRelay (ideal when Szurubooru is isolated on an internal Docker network).
  - **Direct Mode (`REVERSE_PROXY_MODE=false`)**: Media URLs point directly to your public Szurubooru domain for zero proxy overhead.
- **Unified Authentication & Optional Admin Protection**:
  - Supports Danbooru Basic Auth, Token Auth, query parameters, form data, and JSON credentials, automatically adapting to Szurubooru's HTTP Basic Auth.
  - Optional `ADMIN_TOKEN` protects `/admin/timing/*` via `X-Admin-Token` or `Authorization: Bearer <token>`.
- **Hardened Multi-Arch Container**: Slim `python:3.15-slim` image published for `linux/amd64` and `linux/arm64`, running as non-root `appuser` with runtime-only dependencies and configurable `PORT`/`WORKERS`.

---

## Tested Clients

| Client | Platform | Status | Connection Type |
|---|---|---|---|
| [**AnimeBoxes**](https://www.animebox.es/) | iOS / iPadOS | Full Support | Danbooru / Danbooru v2 |
| [**Boorusama**](https://github.com/khoadng/Boorusama) | Android / Desktop | Full Support | Danbooru |
| [**BooruHub (Flexbooru)**](https://github.com/flexbooru/flexbooru) | Android | Full Support | Danbooru |

---

## Quick Start with Docker

### 1. Using Docker Compose (Recommended)

Create or add to your `docker-compose.yml`:

```yaml
services:
  szuru-relay:
    image: ghcr.io/saetron/szururelay:latest
    container_name: szuru-relay
    ports:
      - "9000:9000"
    environment:
      # URL to your internal or external Szurubooru instance
      - SZURUBOORU_URL=http://szurubooru:8080/
      # Set to true if Szurubooru media should stream through this proxy
      - REVERSE_PROXY_MODE=false
      # Public URL of Szurubooru if REVERSE_PROXY_MODE is false
      - DOMAIN_URL=https://booru.example.com/
      - PORT=9000
      # Optional tuning and security settings:
      # - WORKERS=2
      # - CACHE_TTL=30
      # - ADMIN_TOKEN=change-me
    restart: unless-stopped
```

Start the service:

```bash
docker compose up -d
```

### 2. Using Docker CLI

```bash
docker run -d \
  --name szuru-relay \
  -p 9000:9000 \
  -e SZURUBOORU_URL=http://127.0.0.1:8080/ \
  -e REVERSE_PROXY_MODE=false \
  ghcr.io/saetron/szururelay:latest
```

---

## Local Development & Installation

### 1. Clone & Set Up Virtual Environment

```bash
git clone https://github.com/Saetron/SzuruRelay.git
cd SzuruRelay

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

### 2. Lint & Run Test Suite

```bash
ruff check .
pytest -v
```

### 3. Run the Server

**Development Mode (with auto-reload):**
```bash
python app.py
```

**Production ASGI Mode (Uvicorn):**
```bash
uvicorn app:app --host 0.0.0.0 --port 9000 --workers 2
```

---

## Configuration Reference

SzuruRelay follows 12-factor configuration principles: **Environment Variables** take highest precedence, followed by `config.ini` under `[API]`, falling back to safe defaults.

### Environment Variables

| Variable | `config.ini` Key | Default | Description |
|---|---|---|---|
| `SZURUBOORU_URL` | `backend_url` | `http://127.0.0.1:8080/` | Base URL of upstream Szurubooru instance |
| `PORT` | `port` | `9000` | Port on which SzuruRelay listens (also honored in Docker) |
| `WORKERS` | — | `2` | Number of Uvicorn worker processes in Docker |
| `REVERSE_PROXY_MODE` | `reverse_proxy_mode` | `false` | When `true`, rewrites media URLs through SzuruRelay for streaming |
| `DOMAIN_URL` | `domain_url` | `""` | Public Szurubooru domain when `REVERSE_PROXY_MODE=false` |
| `CACHE_TTL` | `cache_ttl` | `30` | TTL cache duration in seconds for tags/autocomplete/counts (`0` disables) |
| `ADMIN_TOKEN` | `admin_token` | `""` | Optional secret required by `/admin/timing/*` (`X-Admin-Token` or `Bearer`) |
| `ENABLE_TIMING_LOGS` | `enable_timing_logs` | `false` | Logs granular execution time breakdown for performance profiling |
| `DEBUG` | `debug` | `false` | Enables Uvicorn reload mode (development only) |

### INI File (`config.ini`)

Copy the template:
```bash
cp config_.ini config.ini
```

```ini
[API]
backend_url = http://127.0.0.1:8080/
port = 9000
reverse_proxy_mode = false
enable_timing_logs = false
cache_ttl = 30
# admin_token =
```

---

## Supported Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/health` | `GET` | Health status, version, and upstream config (`?check_backend=true` probes Szurubooru) |
| `/posts.json` & `/posts` | `GET` | Paginated post listing with tag search, sorting, and `b<id>`/`a<id>` cursors |
| `/posts/{id}.json` & `/posts/{id}` | `GET` | Detailed post metadata and variant URLs |
| `/counts/posts.json` & `/counts/posts` | `GET` | Cached total count of posts matching tag queries |
| `/favorites.json` & `/post_votes.json` | `GET` | Batched check of favorite / upvote status for post IDs |
| `/favorites.json` & `/post_votes.json` | `POST` | Add a post to user favorites |
| `/favorites/{id}.json` & `/post_votes/{id}.json` | `DELETE` | Remove a post from user favorites |
| `/tags.json` & `/tags` | `GET` | Cached tag search by name and category |
| `/autocomplete.json` & `/tags/autocomplete.json` | `GET` | Cached tag autocompletion with usage counts |
| `/users/{id}.json` & `/users.json` | `GET` | User profile details and stats |
| `/profile.json` & `/profile` | `GET` | Authenticated user profile information |
| `/data/{path:path}` | `GET`, `HEAD` | Media streaming proxy (Range / 206 / 304) |
| `/thumbnails/{path:path}` | `GET`, `HEAD` | Thumbnail streaming proxy |
| `/avatars/{path:path}` | `GET`, `HEAD` | User avatar streaming proxy |
| `/admin/timing/*` | `GET`, `POST` | Runtime timing toggles (protected when `ADMIN_TOKEN` is set) |

---

## Client Setup Instructions

To connect your favorite Danbooru app to SzuruRelay:

1. **Booru Type**: Select `Danbooru` (or `Danbooru v2`).
2. **Server URL**: Enter your SzuruRelay host URL (e.g. `http://your-server-ip:9000` or `https://relay.yourdomain.com`).
3. **Authentication**:
   - **Username**: Your Szurubooru username.
   - **Password / API Key**: Your Szurubooru password or API token.
4. **Done**: Browse, search, favorite, and stream media directly from your Szurubooru collection!

---

## Acknowledgements

Special thanks to **[MILES-FAN](https://github.com/MILES-FAN)** and the original **[Szuru-Dan](https://github.com/MILES-FAN/Szuru-Dan)** project for the initial concept and foundation of creating an API translation proxy between Danbooru clients and Szurubooru.

---

## License

This project is licensed under the **European Union Public Licence v1.2** ([EUPL-1.2](LICENSE)).

Portions of this software were originally derived from [Szuru-Dan](https://github.com/MILES-FAN/Szuru-Dan) and are licensed under the **Apache License, Version 2.0** ([Apache-2.0](LICENSE-APACHE)). See [NOTICE](NOTICE) for complete attribution and licensing details.
