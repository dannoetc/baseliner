from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

_DEFAULT_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
_DEFAULT_PERMISSIONS_POLICY = (
    "accelerometer=(), camera=(), geolocation=(), gyroscope=(), "
    "magnetometer=(), microphone=(), payment=(), usb=()"
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Apply a conservative security-header baseline to API responses."""

    def __init__(
        self,
        app,
        *,
        csp: str = _DEFAULT_CSP,
        permissions_policy: str = _DEFAULT_PERMISSIONS_POLICY,
        hsts_value: str = "max-age=31536000; includeSubDomains",
    ) -> None:
        super().__init__(app)
        self.csp = csp
        self.permissions_policy = permissions_policy
        self.hsts_value = hsts_value

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", self.csp)
        response.headers.setdefault("Permissions-Policy", self.permissions_policy)
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Strict-Transport-Security", self.hsts_value)
        return response
