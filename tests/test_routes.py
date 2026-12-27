import base64
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app import create_app
from config import config
from services.auth import extract_auth_from_request
from services.cache import api_cache


@pytest.fixture(autouse=True)
def reset_state():
    api_cache.clear()
    config.ADMIN_TOKEN = ""
    config.CACHE_TTL = 30
    yield
    api_cache.clear()
    config.ADMIN_TOKEN = ""
    config.CACHE_TTL = 30


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    return TestClient(app)


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "version" in data


@patch("app.get_http_client")
def test_health_check_backend_reachable(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(200, json={"config": {}})
    mock_get_client.return_value = mock_client

    response = client.get("/health?check_backend=true")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["backend_reachable"] is True


@patch("app.get_http_client")
def test_health_check_backend_unreachable(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.side_effect = httpx.ConnectError("Connection refused")
    mock_get_client.return_value = mock_client

    response = client.get("/health?check_backend=true")
    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "degraded"
    assert data["backend_reachable"] is False


def test_proxy_path_traversal_blocked(client):
    response = client.get("/data/../../etc/passwd")
    assert response.status_code in (403, 404)

    encoded_response = client.get("/data/..%2F..%2Fetc%2Fpasswd")
    assert encoded_response.status_code in (403, 404)


@patch("routes.posts.get_http_client")
def test_counts_posts(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(200, json={"total": 5432})
    mock_get_client.return_value = mock_client

    response = client.get("/counts/posts.json?tags=cat")
    assert response.status_code == 200
    data = response.json()
    assert data["counts"]["posts"] == 5432
    assert mock_client.get.call_args.kwargs["params"]["fields"] == "id"

    # Second call hits TTL cache without another upstream request
    response2 = client.get("/counts/posts.json?tags=cat")
    assert response2.status_code == 200
    assert response2.json()["counts"]["posts"] == 5432
    assert mock_client.get.await_count == 1

    # CACHE_TTL=0 bypasses cache
    config.CACHE_TTL = 0
    response3 = client.get("/counts/posts.json?tags=cat")
    assert response3.status_code == 200
    assert mock_client.get.await_count == 2


@patch("routes.posts.get_http_client")
def test_search_posts(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(
        200,
        json={
            "results": [
                {
                    "id": 1,
                    "creationTime": "2023-01-01T00:00:00Z",
                    "contentUrl": "data/1.png",
                    "thumbnailUrl": "thumbnails/1.jpg",
                    "tags": [{"names": ["cat"], "category": "general"}],
                    "safety": "safe",
                    "score": 5,
                }
            ],
            "total": 1,
        },
    )
    mock_get_client.return_value = mock_client

    response = client.get("/posts.json?tags=cat&limit=20&page=1")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0]["id"] == 1
    assert data[0]["rating"] == "s"
    assert data[0]["tag_string"] == "cat"
    assert "fields" in mock_client.get.call_args.kwargs["params"]


@patch("routes.posts.get_http_client")
def test_search_posts_cursor_pagination(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(200, json={"results": [], "total": 0})
    mock_get_client.return_value = mock_client

    # Before ID 500
    r_before = client.get("/posts.json?tags=cat&page=b500")
    assert r_before.status_code == 200
    params_b = mock_client.get.call_args.kwargs["params"]
    assert params_b["offset"] == 0
    assert params_b["query"] == "cat id:..499"

    # After ID 500
    r_after = client.get("/posts.json?tags=cat&page=a500")
    assert r_after.status_code == 200
    params_a = mock_client.get.call_args.kwargs["params"]
    assert params_a["offset"] == 0
    assert params_a["query"] == "cat id:501.."

    # Before ID 1 returns empty list immediately without calling backend
    await_count_before = mock_client.get.await_count
    r_end = client.get("/posts.json?tags=cat&page=b1")
    assert r_end.status_code == 200
    assert r_end.json() == []
    assert mock_client.get.await_count == await_count_before


@patch("routes.posts.get_http_client")
def test_get_single_post(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(
        200,
        json={
            "id": 100,
            "creationTime": "2023-01-01T00:00:00Z",
            "contentUrl": "data/100.png",
            "thumbnailUrl": "thumbnails/100.jpg",
            "tags": [],
            "safety": "sketchy",
            "score": 2,
        },
    )
    mock_get_client.return_value = mock_client

    response = client.get("/posts/100.json")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == 100
    assert data["rating"] == "q"
    assert "fields" in mock_client.get.call_args.kwargs["params"]


def test_favorites_empty_post_id_no_crash(client):
    response = client.get("/favorites.json")
    assert response.status_code == 200
    assert response.json() == []


@patch("routes.favorites.get_http_client")
def test_create_favorite(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.post.return_value = httpx.Response(200, json={})
    mock_get_client.return_value = mock_client

    response = client.post("/favorites.json", json={"post_id": 42})
    assert response.status_code == 200
    data = response.json()
    assert data["post_id"] == 42
    assert data["message"] == "Favorite created"


@patch("routes.favorites.get_http_client")
def test_delete_favorite(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.delete.return_value = httpx.Response(200, json={})
    mock_get_client.return_value = mock_client

    response = client.delete("/favorites/42.json")
    assert response.status_code == 200
    assert response.json()["message"] == "Favorite deleted"

    response_vote = client.delete("/post_votes/42.json")
    assert response_vote.status_code == 200
    assert response_vote.json()["message"] == "Favorite deleted"


@patch("routes.tags.get_http_client")
def test_tags_autocomplete(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(
        200,
        json={
            "results": [
                {"names": ["cat"], "category": "general", "usages": 10},
                {"names": ["catherine"], "category": "character", "usages": 2},
            ]
        },
    )
    mock_get_client.return_value = mock_client

    response = client.get("/autocomplete.json?q=cat")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert data[0]["label"] == "cat"
    assert data[0]["category"] == 0
    assert data[1]["label"] == "catherine"
    assert data[1]["category"] == 4
    assert mock_client.get.call_args.kwargs["params"]["fields"] == "names,category,usages"

    # Cached response avoids second upstream call
    response2 = client.get("/autocomplete.json?q=cat")
    assert response2.status_code == 200
    assert len(response2.json()) == 2
    assert mock_client.get.await_count == 1


@patch("routes.tags.get_http_client")
def test_search_tags(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(
        200,
        json={
            "results": [
                {"names": ["artist_name"], "category": "artist", "usages": 50}
            ]
        },
    )
    mock_get_client.return_value = mock_client

    response = client.get("/tags.json?name=artist_name")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["name"] == "artist_name"
    assert data[0]["category"] == 1
    assert mock_client.get.call_args.kwargs["params"]["fields"] == "names,category,usages"


@pytest.mark.asyncio
async def test_auth_extraction_with_colon_in_password():
    credentials = "myuser:pass:word:123"
    encoded = base64.b64encode(credentials.encode("utf-8")).decode("ascii")

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/posts.json",
        "headers": [(b"authorization", f"Basic {encoded}".encode("ascii"))],
        "query_string": b"",
    }
    req = Request(scope)
    login, api_key = await extract_auth_from_request(req)
    assert login == "myuser"
    assert api_key == "pass:word:123"


@patch("routes.users.get_http_client")
def test_profile_authenticated(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(
        200,
        json={
            "name": "testuser",
            "rank": "administrator",
            "creationTime": "2023-01-01T00:00:00Z",
            "lastLoginTime": "2023-01-02T00:00:00Z",
            "uploadedPostCount": 10,
            "favoritePostCount": 5,
            "commentCount": 2,
        },
    )
    mock_get_client.return_value = mock_client

    response = client.get("/profile.json?login=testuser&api_key=secretpass")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "testuser"
    assert data["level"] == 50
    assert data["level_string"] == "Admin"
    assert data["post_upload_count"] == 10
    assert data["favorite_count"] == 5


@patch("routes.users.get_http_client")
def test_get_user_url_encodes_identifier(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(
        200,
        json={"id": 9, "name": "alice bob", "rank": "regular"},
    )
    mock_get_client.return_value = mock_client

    response = client.get("/users/alice%20bob.json")
    assert response.status_code == 200
    called_url = mock_client.get.call_args.args[0]
    assert called_url.endswith("/user/alice%20bob")


def test_admin_timing_endpoints(client):
    r1 = client.post("/admin/timing/enable")
    assert r1.status_code == 200
    assert r1.json()["status"] == "enabled"

    r2 = client.get("/admin/timing/status")
    assert r2.status_code == 200
    assert r2.json()["status"] == "enabled"

    r3 = client.post("/admin/timing/toggle")
    assert r3.status_code == 200
    assert r3.json()["status"] == "disabled"

    r4 = client.post("/admin/timing/disable")
    assert r4.status_code == 200
    assert r4.json()["status"] == "disabled"


def test_admin_timing_requires_token_when_configured(client):
    config.ADMIN_TOKEN = "super-secret"

    assert client.get("/admin/timing/status").status_code == 403
    assert (
        client.get("/admin/timing/status", headers={"X-Admin-Token": "wrong"}).status_code
        == 403
    )
    assert (
        client.get(
            "/admin/timing/status", headers={"X-Admin-Token": "super-secret"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/admin/timing/enable",
            headers={"Authorization": "Bearer super-secret"},
        ).status_code
        == 200
    )
    client.post("/admin/timing/disable", headers={"X-Admin-Token": "super-secret"})


@patch("routes.favorites.get_http_client")
def test_get_favorites_concurrent_batch(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(
        200,
        json={
            "results": [
                {
                    "id": 10,
                    "creationTime": "2023-01-01T00:00:00Z",
                    "favoritedBy": [{"name": "alice"}],
                },
                {
                    "id": 20,
                    "creationTime": "2023-01-02T00:00:00Z",
                    "favoritedBy": [{"name": "bob"}],
                },
            ]
        },
    )
    mock_get_client.return_value = mock_client

    response = client.get(
        "/favorites.json?search[post_id]=10,20&login=alice&api_key=secret"
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["post_id"] == 10
    assert mock_client.get.await_count == 1
    assert mock_client.get.call_args.kwargs["params"]["query"] == "id:10,20"


@patch("routes.proxy.get_http_client")
def test_proxy_streaming_success(mock_get_client, client):
    mock_client = MagicMock()
    mock_client.build_request.return_value = httpx.Request(
        "GET", "http://127.0.0.1:8080/data/sample.mp4"
    )

    mock_resp = MagicMock()
    mock_resp.status_code = 206
    mock_resp.headers = {
        "content-type": "video/mp4",
        "content-length": "4",
        "content-range": "bytes 0-3/100",
    }

    async def fake_iter(chunk_size=65536):
        assert chunk_size == 65536
        yield b"data"

    mock_resp.aiter_bytes = fake_iter
    mock_resp.aclose = AsyncMock()
    mock_client.send = AsyncMock(return_value=mock_resp)
    mock_get_client.return_value = mock_client

    response = client.get(
        "/data/sample.mp4",
        headers={"Range": "bytes=0-3", "Accept-Encoding": "gzip"},
    )
    assert response.status_code == 206
    assert response.content == b"data"
    assert response.headers["Accept-Ranges"] == "bytes"
    assert "content-encoding" not in response.headers
    mock_resp.aclose.assert_awaited_once()


@patch("routes.proxy.get_http_client")
def test_proxy_head_and_304_and_special_filename(mock_get_client, client):
    mock_client = MagicMock()
    mock_client.build_request.side_effect = lambda method, url, headers=None: httpx.Request(
        method, url, headers=headers
    )

    # HEAD request with special characters in filename
    head_resp = MagicMock()
    head_resp.status_code = 200
    head_resp.headers = {
        "content-type": "video/mp4",
        "content-length": "1234",
        "etag": '"abc"',
    }
    head_resp.aclose = AsyncMock()
    mock_client.send = AsyncMock(return_value=head_resp)
    mock_get_client.return_value = mock_client

    res_head = client.head("/data/my%20file%20%231.mp4")
    assert res_head.status_code == 200
    assert res_head.headers["Accept-Ranges"] == "bytes"
    assert res_head.headers["Content-Length"] == "1234"
    assert res_head.content == b""
    built_url = mock_client.build_request.call_args.args[1]
    assert built_url.endswith("/data/my%20file%20%231.mp4")
    head_resp.aclose.assert_awaited_once()

    # 304 Not Modified forwarding If-None-Match
    resp_304 = MagicMock()
    resp_304.status_code = 304
    resp_304.headers = {"etag": '"abc"', "last-modified": "Wed, 01 Jan 2025 00:00:00 GMT"}
    resp_304.aclose = AsyncMock()
    mock_client.send = AsyncMock(return_value=resp_304)

    res_304 = client.get("/data/sample.png", headers={"If-None-Match": '"abc"'})
    assert res_304.status_code == 304
    assert res_304.headers["Etag"] == '"abc"'
    assert mock_client.build_request.call_args.kwargs["headers"]["If-None-Match"] == '"abc"'
    resp_304.aclose.assert_awaited_once()


@patch("routes.posts.get_http_client")
def test_selective_gzip_compresses_large_json(mock_get_client, client):
    mock_client = AsyncMock()
    mock_client.get.return_value = httpx.Response(
        200,
        json={
            "results": [
                {
                    "id": i,
                    "creationTime": "2023-01-01T00:00:00Z",
                    "contentUrl": f"data/{i}.png",
                    "thumbnailUrl": f"thumbnails/{i}.jpg",
                    "tags": [{"names": [f"tag_{i}"], "category": "general"}],
                    "safety": "safe",
                    "score": i,
                }
                for i in range(1, 6)
            ],
            "total": 5,
        },
    )
    mock_get_client.return_value = mock_client

    response = client.get("/posts.json", headers={"Accept-Encoding": "gzip"})
    assert response.status_code == 200
    assert response.headers.get("content-encoding") == "gzip"
    assert len(response.json()) == 5
