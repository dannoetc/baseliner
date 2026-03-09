#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def _percentile(sorted_values: list[float], percentile: float) -> float:
    if not sorted_values:
        return 0.0
    rank = max(
        0, min(len(sorted_values) - 1, round((percentile / 100.0) * (len(sorted_values) - 1)))
    )
    return sorted_values[rank]


def _parse_headers(raw_headers: list[str]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for raw in raw_headers:
        key, sep, value = raw.partition(":")
        if not sep:
            raise SystemExit(f"invalid header {raw!r}; expected 'Name: value'")
        headers[key.strip()] = value.strip()
    return headers


def _request_once(
    *,
    url: str,
    method: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout_seconds: float,
    ssl_context: ssl.SSLContext | None,
) -> dict[str, object]:
    started = time.perf_counter()
    request = Request(url, data=body, method=method, headers=headers)
    try:
        with urlopen(request, timeout=timeout_seconds, context=ssl_context) as response:
            response.read()
            status_code = int(getattr(response, "status", 0) or 0)
            ok = 200 <= status_code < 400
            error = None
    except HTTPError as exc:
        exc.read()
        status_code = int(exc.code)
        ok = False
        error = None
    except URLError as exc:
        status_code = 0
        ok = False
        error = str(exc.reason)
    except Exception as exc:  # pragma: no cover - defensive fallback
        status_code = 0
        ok = False
        error = str(exc)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    return {
        "ok": ok,
        "status_code": status_code,
        "elapsed_ms": elapsed_ms,
        "error": error,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Lightweight HTTP latency probe for Baseliner launch baselines."
    )
    parser.add_argument("url", help="Target URL")
    parser.add_argument("--method", default="GET", help="HTTP method (default: GET)")
    parser.add_argument(
        "--count", type=int, default=25, help="Measured request count (default: 25)"
    )
    parser.add_argument("--warmup", type=int, default=3, help="Warmup request count (default: 3)")
    parser.add_argument(
        "--concurrency", type=int, default=1, help="Concurrent worker count (default: 1)"
    )
    parser.add_argument("--timeout-seconds", type=float, default=10.0, help="Per-request timeout")
    parser.add_argument(
        "--header",
        action="append",
        default=[],
        help="Repeatable header in 'Name: value' form",
    )
    parser.add_argument("--body", default="", help="Inline request body")
    parser.add_argument("--body-file", default="", help="Path to request body file")
    parser.add_argument(
        "--insecure", action="store_true", help="Disable TLS certificate verification"
    )
    args = parser.parse_args()

    body_text = args.body
    if args.body_file:
        body_text = Path(args.body_file).read_text(encoding="utf-8")
    body = body_text.encode("utf-8") if body_text else None

    headers = _parse_headers(list(args.header))
    ssl_context: ssl.SSLContext | None = None
    if args.insecure:
        ssl_context = ssl._create_unverified_context()

    for _ in range(max(0, int(args.warmup))):
        _request_once(
            url=args.url,
            method=args.method.upper(),
            headers=headers,
            body=body,
            timeout_seconds=max(0.1, float(args.timeout_seconds)),
            ssl_context=ssl_context,
        )

    started = time.perf_counter()
    results: list[dict[str, object]] = []
    with ThreadPoolExecutor(max_workers=max(1, int(args.concurrency))) as executor:
        futures = [
            executor.submit(
                _request_once,
                url=args.url,
                method=args.method.upper(),
                headers=headers,
                body=body,
                timeout_seconds=max(0.1, float(args.timeout_seconds)),
                ssl_context=ssl_context,
            )
            for _ in range(max(1, int(args.count)))
        ]
        for future in as_completed(futures):
            results.append(future.result())
    total_elapsed_ms = round((time.perf_counter() - started) * 1000, 2)

    latencies = sorted(float(item["elapsed_ms"]) for item in results)
    status_counts: dict[str, int] = {}
    for item in results:
        key = str(item["status_code"])
        status_counts[key] = status_counts.get(key, 0) + 1

    summary = {
        "url": args.url,
        "method": args.method.upper(),
        "count": len(results),
        "warmup": max(0, int(args.warmup)),
        "concurrency": max(1, int(args.concurrency)),
        "timeout_seconds": max(0.1, float(args.timeout_seconds)),
        "success_count": sum(1 for item in results if bool(item["ok"])),
        "failure_count": sum(1 for item in results if not bool(item["ok"])),
        "status_counts": status_counts,
        "total_elapsed_ms": total_elapsed_ms,
        "latency_ms": {
            "min": latencies[0] if latencies else 0.0,
            "p50": _percentile(latencies, 50),
            "p95": _percentile(latencies, 95),
            "p99": _percentile(latencies, 99),
            "max": latencies[-1] if latencies else 0.0,
        },
        "errors": [item["error"] for item in results if item["error"]],
    }
    json.dump(summary, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0 if summary["failure_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
