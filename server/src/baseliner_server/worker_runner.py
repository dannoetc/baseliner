from __future__ import annotations

import asyncio

from baseliner_server.services.worker_runtime import (
    build_worker_arg_parser,
    iter_worker_specs,
    run_worker_process,
)


def main() -> int:
    parser = build_worker_arg_parser()
    args = parser.parse_args()

    if args.list_workers:
        for spec in iter_worker_specs():
            print(spec.key)
        return 0

    return asyncio.run(run_worker_process(selected=args.workers))


if __name__ == "__main__":
    raise SystemExit(main())
