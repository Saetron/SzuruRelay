import json
from typing import Any

import httpx
from fastapi.responses import JSONResponse

try:
    import orjson
    from fastapi.responses import ORJSONResponse

    HAS_ORJSON = True
    FastJSONResponse = ORJSONResponse

    def parse_json_bytes(content: bytes) -> Any:
        return orjson.loads(content)

    def parse_response_json(response: httpx.Response) -> Any:
        return orjson.loads(response.content)

except ImportError:
    HAS_ORJSON = False
    FastJSONResponse = JSONResponse

    def parse_json_bytes(content: bytes) -> Any:
        return json.loads(content)

    def parse_response_json(response: httpx.Response) -> Any:
        return response.json()
