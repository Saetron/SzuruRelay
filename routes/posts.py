import logging

import httpx
from fastapi import APIRouter, Request

from config import config
from models.converters import convert_post_format
from services.auth import get_auth_headers
from services.cache import api_cache
from services.http_client import get_http_client
from services.json_utils import FastJSONResponse, parse_response_json
from services.timing import RequestTimer, Timer
from services.url_helper import get_current_domain
from utils import parse_query, strip_json_suffix

logger = logging.getLogger(__name__)
posts_router = APIRouter()

_POST_FIELDS = (
    "id,creationTime,lastEditTime,canvasWidth,canvasHeight,fileSize,"
    "checksumMD5,safety,score,source,contentUrl,thumbnailUrl,tags,"
    "user,ownFavorite,favoritedBy"
)


@posts_router.get("/posts")
@posts_router.get("/posts.json")
async def search_posts(request: Request):
    timer = RequestTimer("search_posts")
    timer.checkpoint("Request started")

    # Parse query parameters safely
    with Timer("Parse query parameters"):
        raw_query = request.query_params.get("tags", "")
        query = parse_query(raw_query)

        # Parse limit
        try:
            raw_limit = request.query_params.get("limit", "40")
            limit = max(1, min(int(raw_limit), 100))
        except (ValueError, TypeError):
            limit = 40

        # Parse page (supports Danbooru cursor pagination: b<id> / a<id>)
        raw_page = request.query_params.get("page", "1").strip()
        offset = 0
        if raw_page and raw_page[0] in ("b", "B") and raw_page[1:].isdigit():
            cursor_id = int(raw_page[1:])
            if cursor_id <= 1:
                return FastJSONResponse([], status_code=200)
            cursor_token = f"id:..{cursor_id - 1}"
            query = f"{query} {cursor_token}".strip()
        elif raw_page and raw_page[0] in ("a", "A") and raw_page[1:].isdigit():
            cursor_id = int(raw_page[1:])
            cursor_token = f"id:{cursor_id + 1}.."
            query = f"{query} {cursor_token}".strip()
        else:
            try:
                page = max(1, int(raw_page))
            except (ValueError, TypeError):
                page = 1
            offset = (page - 1) * limit

    timer.checkpoint("Query parameters parsed")

    with Timer("Get authentication headers"):
        headers, login, _ = await get_auth_headers(request)

    timer.checkpoint("Authentication processed")

    api_url = f"{config.SZURUBOORU_API_URL}/posts"
    params = {
        "offset": offset,
        "limit": limit,
        "query": query,
        "fields": _POST_FIELDS,
    }

    timer.checkpoint("API request prepared")

    client = get_http_client()
    with Timer("Szurubooru API request"):
        try:
            response = await client.get(api_url, params=params, headers=headers, timeout=30.0)
        except httpx.TimeoutException:
            logger.error(f"API request timeout for query: {raw_query}")
            return FastJSONResponse({"message": "API request timeout"}, status_code=504)
        except httpx.RequestError as e:
            logger.error(f"API request failed: {e}")
            return FastJSONResponse({"message": "API request failed"}, status_code=500)

    timer.checkpoint("Szurubooru API response received")

    if response.status_code == 200:
        with Timer("Parse JSON response"):
            try:
                szuru_posts = parse_response_json(response)
            except ValueError:
                return FastJSONResponse([], status_code=200)

        timer.checkpoint("JSON parsed")

        with Timer("Convert post formats"):
            results = szuru_posts.get("results", [])
            base_domain = get_current_domain(request)
            danbooru_posts = [
                convert_post_format(
                    post, login=login, request=request, base_domain=base_domain
                )
                for post in results
            ]

        timer.checkpoint("All posts converted")
        timer.summary()

        return FastJSONResponse(danbooru_posts, status_code=200)
    else:
        timer.checkpoint(f"API error: {response.status_code}")
        timer.summary()
        return FastJSONResponse({"message": "Failed to fetch posts"}, status_code=response.status_code)


@posts_router.get("/posts/{post_id}.json")
@posts_router.get("/posts/{post_id}")
async def get_post(post_id: str, request: Request):
    clean_id = strip_json_suffix(post_id)
    try:
        pid = int(clean_id)
    except ValueError:
        return FastJSONResponse({"message": "Invalid post ID"}, status_code=400)

    timer = RequestTimer(f"post-{pid}")
    timer.checkpoint("Single post request started")

    with Timer("Get authentication headers"):
        headers, login, _ = await get_auth_headers(request)

    timer.checkpoint("Authentication processed")

    client = get_http_client()
    with Timer("Szurubooru API request"):
        try:
            response = await client.get(
                f"{config.SZURUBOORU_API_URL}/post/{pid}",
                params={"fields": _POST_FIELDS},
                headers=headers,
                timeout=20.0,
            )
        except httpx.RequestError as e:
            logger.error(f"Failed to fetch post {pid}: {e}")
            return FastJSONResponse({"message": "API request failed"}, status_code=500)

    timer.checkpoint("API response received")

    if response.status_code == 200:
        with Timer("Parse JSON and convert format"):
            szuru_post = parse_response_json(response)
            base_domain = get_current_domain(request)
            danbooru_post = convert_post_format(
                szuru_post, login=login, request=request, base_domain=base_domain
            )

        timer.checkpoint("Post converted")
        timer.summary()

        return FastJSONResponse(danbooru_post, status_code=200)
    else:
        timer.checkpoint(f"API error: {response.status_code}")
        timer.summary()
        return FastJSONResponse({"message": "Post not found"}, status_code=response.status_code)


@posts_router.get("/counts/posts.json")
@posts_router.get("/counts/posts")
async def get_post_count(request: Request):
    raw_query = request.query_params.get("tags", "")
    query = parse_query(raw_query)
    headers, login, _ = await get_auth_headers(request)

    cache_key = ("count", query, login or "")
    cached = api_cache.get(cache_key)
    if cached is not None:
        return FastJSONResponse(cached, status_code=200)

    client = get_http_client()
    try:
        response = await client.get(
            f"{config.SZURUBOORU_API_URL}/posts",
            params={"offset": 0, "limit": 1, "query": query, "fields": "id"},
            headers=headers,
            timeout=10.0,
        )
        if response.status_code == 200:
            data = parse_response_json(response)
            total = data.get("total", 0)
            payload = {"counts": {"posts": total}}
            api_cache.set(cache_key, payload)
            return FastJSONResponse(payload, status_code=200)
    except httpx.RequestError as e:
        logger.warning(f"Failed to fetch post count: {e}")

    return FastJSONResponse({"counts": {"posts": 0}}, status_code=200)
