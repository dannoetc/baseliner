import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping

try:
    import requests  # type: ignore[import-untyped]
except ModuleNotFoundError:  # pragma: no cover - fallback for constrained envs
    requests = None  # type: ignore[assignment]

LogFn = Callable[[dict[str, Any]], None]


@dataclass
class ApiResponse:
    data: Any
    status: int
    headers: dict[str, str]
    request_id: str | None

    # Compatibility alias: some callers expect `status_code`
    # like `requests.Response.status_code`.
    @property
    def status_code(self) -> int:
        return self.status


def _request_id_from_headers(headers: Mapping[str, str] | None) -> str | None:
    if not headers:
        return None

    lower = {str(k).lower(): v for k, v in headers.items()}
    for key in ("x-request-id", "x-requestid", "x-ms-request-id", "request-id"):
        if key in lower:
            return str(lower[key])
    return None


def _emit_log(log_fn: LogFn | None, event: dict[str, Any]) -> None:
    if log_fn is None:
        return
    try:
        log_fn(event)
    except Exception:
        # Never let logging break HTTP handling
        pass


class ApiClient:
    def __init__(
        self,
        base_url: str,
        device_token: str | None = None,
        timeout_s: int = 30,
        *,
        correlation_id: str | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.device_token = device_token
        self.timeout_s = timeout_s
        self.correlation_id = correlation_id
        self._session: Any | None = None
        self._session_failed = False

    def _require_requests(self) -> Any:
        if requests is None:
            raise RuntimeError(
                "The 'requests' package is required for Baseliner agent HTTP operations. "
                "Install it (pip install requests) or include it in the agent environment."
            )
        return requests

    def _request_callable(self) -> Callable[..., Any]:
        req = self._require_requests()
        if self._session is None and not self._session_failed:
            try:
                self._session = req.Session()
            except Exception:
                self._session_failed = True
        if self._session is not None:
            return self._session.request
        return req.request

    def _headers(
        self,
        *,
        correlation_id: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, str]:
        h = {"Accept": "application/json"}
        if self.device_token:
            h["Authorization"] = f"Bearer {self.device_token}"
        cid = correlation_id or self.correlation_id
        if cid:
            h["X-Correlation-ID"] = str(cid)
        if extra_headers:
            h.update(extra_headers)
        return h

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        retries: int = 2,
        payload: Any | None = None,
        extra_headers: dict[str, str] | None = None,
        log_fn: LogFn | None = None,
        correlation_id: str | None = None,
    ) -> ApiResponse:
        url = f"{self.base_url}{path}"
        last_exc: Exception | None = None

        for attempt in range(retries + 1):
            resp = None
            request_fn = self._request_callable()
            _emit_log(
                log_fn,
                {
                    "level": "info",
                    "event": "http_request",
                    "url": url,
                    "method": method,
                    "attempt": attempt + 1,
                    "correlation_id": correlation_id or self.correlation_id,
                },
            )
            try:
                resp = request_fn(
                    method,
                    url,
                    json=payload,
                    headers=self._headers(
                        correlation_id=correlation_id,
                        extra_headers=extra_headers,
                    ),
                    timeout=self.timeout_s,
                )
                request_id = _request_id_from_headers(resp.headers)
                _emit_log(
                    log_fn,
                    {
                        "level": "info",
                        "event": "http_response",
                        "url": url,
                        "method": method,
                        "attempt": attempt + 1,
                        "status": resp.status_code,
                        "request_id": request_id,
                        "correlation_id": correlation_id or self.correlation_id,
                    },
                )
                resp.raise_for_status()
                return ApiResponse(
                    data=resp.json(),
                    status=resp.status_code,
                    headers=dict(resp.headers),
                    request_id=request_id,
                )
            except Exception as e:
                last_exc = e
                request_id = _request_id_from_headers(resp.headers if resp is not None else None)
                _emit_log(
                    log_fn,
                    {
                        "level": "warning",
                        "event": "http_error",
                        "url": url,
                        "method": method,
                        "attempt": attempt + 1,
                        "status": getattr(resp, "status_code", None),
                        "request_id": request_id,
                        "correlation_id": correlation_id or self.correlation_id,
                        "error": str(e),
                    },
                )

                if attempt < retries:
                    time.sleep(2**attempt)
                    continue

                if last_exc is not None:
                    raise last_exc

        if last_exc is not None:  # pragma: no cover
            raise last_exc

        raise RuntimeError("HTTP request failed without exception")  # pragma: no cover

    def request_json(
        self,
        method: str,
        path: str,
        *,
        payload: Any | None = None,
        retries: int = 2,
        expected_statuses: set[int] | None = None,
        extra_headers: dict[str, str] | None = None,
        log_fn: LogFn | None = None,
        correlation_id: str | None = None,
    ) -> ApiResponse:
        """Issue a request and return parsed JSON when available.

        This is like _request_json, but can gracefully handle:
          - 204 No Content (returns data=None)
          - expected non-2xx statuses (e.g. 409) without raising
        """
        expected = expected_statuses or {200}
        url = f"{self.base_url}{path}"
        last_exc: Exception | None = None

        for attempt in range(retries + 1):
            resp = None
            request_fn = self._request_callable()
            _emit_log(
                log_fn,
                {
                    "level": "info",
                    "event": "http_request",
                    "url": url,
                    "method": method,
                    "attempt": attempt + 1,
                    "correlation_id": correlation_id or self.correlation_id,
                },
            )
            try:
                resp = request_fn(
                    method,
                    url,
                    json=payload,
                    headers=self._headers(
                        correlation_id=correlation_id,
                        extra_headers=extra_headers,
                    ),
                    timeout=self.timeout_s,
                )
                request_id = _request_id_from_headers(resp.headers)
                _emit_log(
                    log_fn,
                    {
                        "level": "info",
                        "event": "http_response",
                        "url": url,
                        "method": method,
                        "attempt": attempt + 1,
                        "status": resp.status_code,
                        "request_id": request_id,
                        "correlation_id": correlation_id or self.correlation_id,
                    },
                )

                # Treat 204/304 as successful no-content responses.
                if resp.status_code in {204, 304}:
                    return ApiResponse(
                        data=None,
                        status=resp.status_code,
                        headers=dict(resp.headers),
                        request_id=request_id,
                    )

                # If caller expects a non-2xx status, don't raise.
                if resp.status_code in expected and not (200 <= resp.status_code < 300):
                    return ApiResponse(
                        data=resp.json() if resp.content else None,
                        status=resp.status_code,
                        headers=dict(resp.headers),
                        request_id=request_id,
                    )

                resp.raise_for_status()
                return ApiResponse(
                    data=resp.json() if resp.content else None,
                    status=resp.status_code,
                    headers=dict(resp.headers),
                    request_id=request_id,
                )
            except Exception as e:
                last_exc = e
                request_id = _request_id_from_headers(resp.headers if resp is not None else None)
                _emit_log(
                    log_fn,
                    {
                        "level": "warning",
                        "event": "http_error",
                        "url": url,
                        "method": method,
                        "attempt": attempt + 1,
                        "status": getattr(resp, "status_code", None),
                        "request_id": request_id,
                        "correlation_id": correlation_id or self.correlation_id,
                        "error": str(e),
                    },
                )

                if attempt < retries:
                    time.sleep(2**attempt)
                    continue

                if last_exc is not None:
                    raise last_exc

        if last_exc is not None:  # pragma: no cover
            raise last_exc

        raise RuntimeError("HTTP request failed without exception")  # pragma: no cover

    def post_json(
        self,
        path: str,
        payload: Any,
        retries: int = 2,
        *,
        log_fn: LogFn | None = None,
        correlation_id: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> ApiResponse:
        return self._request_json(
            "POST",
            path,
            payload=payload,
            retries=retries,
            log_fn=log_fn,
            correlation_id=correlation_id,
            extra_headers=extra_headers,
        )

    def get_json(
        self,
        path: str,
        retries: int = 2,
        *,
        log_fn: LogFn | None = None,
        correlation_id: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> ApiResponse:
        return self._request_json(
            "GET",
            path,
            retries=retries,
            log_fn=log_fn,
            correlation_id=correlation_id,
            extra_headers=extra_headers,
        )

    def close(self) -> None:
        session = self._session
        self._session = None
        if session is None:
            return
        try:
            session.close()
        except Exception:
            pass
