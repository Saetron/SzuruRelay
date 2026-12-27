import secrets
from typing import Optional

from fastapi import APIRouter, Request, Response

from config import config
from services.json_utils import FastJSONResponse
from services.timing import TimingControl

admin_router = APIRouter()


def _verify_admin_token(request: Request) -> Optional[Response]:
    """Enforce optional ADMIN_TOKEN authentication on admin endpoints."""
    expected = config.ADMIN_TOKEN
    if not expected:
        return None

    provided = request.headers.get("x-admin-token", "")
    if not provided:
        auth_header = request.headers.get("authorization", "")
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() == "bearer":
            provided = token.strip()

    if not provided or not secrets.compare_digest(provided, expected):
        return FastJSONResponse({"message": "Forbidden"}, status_code=403)

    return None


@admin_router.post("/admin/timing/enable")
async def enable_timing(request: Request):
    """Enable performance timing logs"""
    denied = _verify_admin_token(request)
    if denied is not None:
        return denied
    TimingControl.enable()
    return FastJSONResponse(
        {"message": "Timing logs enabled", "status": "enabled"}, status_code=200
    )


@admin_router.post("/admin/timing/disable")
async def disable_timing(request: Request):
    """Disable performance timing logs"""
    denied = _verify_admin_token(request)
    if denied is not None:
        return denied
    TimingControl.disable()
    return FastJSONResponse(
        {"message": "Timing logs disabled", "status": "disabled"}, status_code=200
    )


@admin_router.post("/admin/timing/toggle")
async def toggle_timing(request: Request):
    """Toggle performance timing logs status"""
    denied = _verify_admin_token(request)
    if denied is not None:
        return denied
    TimingControl.toggle()
    status = "enabled" if TimingControl.status() else "disabled"
    return FastJSONResponse(
        {"message": f"Timing logs {status}", "status": status}, status_code=200
    )


@admin_router.get("/admin/timing/status")
async def timing_status(request: Request):
    """Get performance timing logs status"""
    denied = _verify_admin_token(request)
    if denied is not None:
        return denied
    status = "enabled" if TimingControl.status() else "disabled"
    return FastJSONResponse({"status": status}, status_code=200)
