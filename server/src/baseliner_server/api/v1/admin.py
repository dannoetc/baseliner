"""Compatibility wrapper for admin routes.

The admin API is now split into domain routers under
`baseliner_server.api.v1.admin`.
"""

from baseliner_server.api.v1.admin import router

__all__ = ["router"]
