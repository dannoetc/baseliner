from __future__ import annotations

import argparse
import json
from typing import Sequence

from .http import ControlPlaneClient
from .validator import (
    catalog_status,
    seed_catalog,
    validate_catalog,
    validate_winget,
    verify_receivers,
)


def _add_cp_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--cp-base-url", required=True, help="Control-plane API base URL")
    parser.add_argument("--cp-admin-key", required=True, help="Control-plane admin key")


def _parse_tenants(args: argparse.Namespace) -> list[tuple[str, str]]:
    base_urls: list[str] = args.tenant_base_url or []
    admin_keys: list[str] = args.tenant_admin_key or []
    if not base_urls:
        raise ValueError("at least one --tenant-base-url is required")
    if not admin_keys:
        raise ValueError("at least one --tenant-admin-key is required")
    if len(admin_keys) == 1 and len(base_urls) > 1:
        return [(url, admin_keys[0]) for url in base_urls]
    if len(admin_keys) != len(base_urls):
        raise ValueError(
            "tenant-admin-key count must be 1 or match tenant-base-url count exactly"
        )
    return list(zip(base_urls, admin_keys, strict=True))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="baseliner-software-validator")
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate-winget", help="Validate one winget software version")
    _add_cp_common(validate)
    validate.add_argument("--item-id", required=True, help="Software item UUID")
    validate.add_argument("--version", required=True, help="Software version string")
    validate.add_argument(
        "--validation-profile",
        default="winget-install-v1",
        help="Validation profile identifier",
    )
    validate.add_argument("--correlation-id", help="Correlation identifier")
    validate.add_argument("--package-id", help="Override package id")
    validate.add_argument("--source", help="Override winget source")
    validate.set_defaults(keep_installed=True)
    validate.add_argument(
        "--keep-installed",
        dest="keep_installed",
        action="store_true",
        help="Keep software installed after validation (default)",
    )
    validate.add_argument(
        "--cleanup",
        dest="keep_installed",
        action="store_false",
        help="Run post-run uninstall cleanup",
    )
    validate.set_defaults(skip_preclean=True)
    validate.add_argument(
        "--preclean",
        dest="skip_preclean",
        action="store_false",
        help="Run pre-run uninstall before validation",
    )
    validate.add_argument(
        "--skip-preclean",
        dest="skip_preclean",
        action="store_true",
        help="Skip pre-run uninstall (default)",
    )

    receivers = sub.add_parser("verify-receivers", help="Verify tenant feed receivers")
    receivers.add_argument("--item-id", required=True, help="Software item UUID")
    receivers.add_argument("--version", required=True, help="Software version string")
    receivers.add_argument(
        "--tenant-base-url",
        action="append",
        help="Tenant base URL (repeatable)",
    )
    receivers.add_argument(
        "--tenant-admin-key",
        action="append",
        help="Tenant admin key (repeatable; one key can be reused for all tenants)",
    )

    publish = sub.add_parser("recommend-publish", help="Show revision publish preflight summary")
    _add_cp_common(publish)
    publish.add_argument("--revision", required=True, help="Revision id")

    seed = sub.add_parser(
        "seed-catalog",
        help="Create/update software library items from a formal catalog file",
    )
    _add_cp_common(seed)
    seed.add_argument("--catalog-path", required=True, help="Path to catalog YAML")
    seed.add_argument("--dry-run", action="store_true", help="Preview actions only")

    validate_catalog_cmd = sub.add_parser(
        "validate-catalog",
        help="Run validation for catalog entries",
    )
    _add_cp_common(validate_catalog_cmd)
    validate_catalog_cmd.add_argument("--catalog-path", required=True, help="Path to catalog YAML")
    validate_catalog_cmd.add_argument("--dry-run", action="store_true", help="Preview runs only")
    validate_catalog_cmd.add_argument("--only-priority", help="Filter to one priority (e.g., P0)")
    validate_catalog_cmd.add_argument("--only-category", help="Filter to one category")
    validate_catalog_cmd.set_defaults(keep_installed=True)
    validate_catalog_cmd.add_argument(
        "--keep-installed",
        dest="keep_installed",
        action="store_true",
        help="Keep software installed after validation (default)",
    )
    validate_catalog_cmd.add_argument(
        "--cleanup",
        dest="keep_installed",
        action="store_false",
        help="Run post-run uninstall cleanup",
    )
    validate_catalog_cmd.set_defaults(skip_preclean=True)
    validate_catalog_cmd.add_argument(
        "--preclean",
        dest="skip_preclean",
        action="store_false",
        help="Run pre-run uninstall before validation",
    )
    validate_catalog_cmd.add_argument(
        "--skip-preclean",
        dest="skip_preclean",
        action="store_true",
        help="Skip pre-run uninstall (default)",
    )

    status_cmd = sub.add_parser(
        "catalog-status",
        help="Show control-plane validation status for catalog entries",
    )
    _add_cp_common(status_cmd)
    status_cmd.add_argument("--catalog-path", required=True, help="Path to catalog YAML")

    args = parser.parse_args(argv)

    if args.command == "validate-winget":
        result = validate_winget(
            cp_base_url=args.cp_base_url,
            cp_admin_key=args.cp_admin_key,
            item_id=args.item_id,
            version=args.version,
            validation_profile=args.validation_profile,
            correlation_id=args.correlation_id,
            keep_installed=bool(args.keep_installed),
            skip_preclean=bool(args.skip_preclean),
            package_id_override=args.package_id,
            source_override=args.source,
        )
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "verify-receivers":
        tenants = _parse_tenants(args)
        result = verify_receivers(item_id=args.item_id, version=args.version, tenants=tenants)
        print(json.dumps(result, indent=2))
        failures = [t for t in result.get("tenants", []) if not t.get("ok")]
        return 1 if failures else 0

    if args.command == "recommend-publish":
        client = ControlPlaneClient(base_url=args.cp_base_url, admin_key=args.cp_admin_key)
        preflight = client.get_publish_preflight(args.revision)
        print(json.dumps(preflight, indent=2))
        blocked = bool(preflight.get("blocked"))
        return 2 if blocked else 0

    if args.command == "seed-catalog":
        result = seed_catalog(
            cp_base_url=args.cp_base_url,
            cp_admin_key=args.cp_admin_key,
            catalog_path=args.catalog_path,
            dry_run=bool(args.dry_run),
        )
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "validate-catalog":
        result = validate_catalog(
            cp_base_url=args.cp_base_url,
            cp_admin_key=args.cp_admin_key,
            catalog_path=args.catalog_path,
            dry_run=bool(args.dry_run),
            only_priority=args.only_priority,
            only_category=args.only_category,
            keep_installed=bool(args.keep_installed),
            skip_preclean=bool(args.skip_preclean),
        )
        print(json.dumps(result, indent=2))
        failed = [item for item in result.get("results", []) if item.get("status") == "failed"]
        return 1 if failed else 0

    if args.command == "catalog-status":
        result = catalog_status(
            cp_base_url=args.cp_base_url,
            cp_admin_key=args.cp_admin_key,
            catalog_path=args.catalog_path,
        )
        print(json.dumps(result, indent=2))
        return 0

    return 0
