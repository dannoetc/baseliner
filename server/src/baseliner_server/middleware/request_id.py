from __future__ import annotations

import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Ensures every request has an X-Request-ID header and exposes it on request.state."""

    header_name = "X-Request-ID"

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get(self.header_name) or str(uuid.uuid4())
        try:
            request.state.request_id = request_id
        except Exception:
            pass

        response = await call_next(request)
        try:
            response.headers[self.header_name] = request_id
        except Exception:
            pass
        return response
