"""Bearer-token checks for the two independent credentials."""

from __future__ import annotations

import secrets

from fastapi import Header, HTTPException, Request, status


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None


async def require_upload_token(
    request: Request,
    authorization: str | None = Header(default=None),
) -> None:
    expected = request.app.state.settings.upload_token
    supplied = _extract_bearer(authorization)
    if not supplied or not secrets.compare_digest(supplied, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid upload token")


async def require_view_token(
    request: Request,
    x_view_token: str | None = Header(default=None, alias="X-View-Token"),
) -> None:
    expected = request.app.state.settings.view_token
    if not x_view_token or not secrets.compare_digest(x_view_token, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid view token")
