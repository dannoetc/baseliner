from __future__ import annotations

import hashlib
import io
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from baseliner_server.core.config import settings


def _normalize_prefix(value: str) -> str:
    cleaned = (value or "").strip().strip("/")
    return cleaned or "reports"


def _sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


@dataclass
class ExportStoreResult:
    storage_backend: str
    object_key: str | None = None
    file_path: str | None = None
    file_size_bytes: int = 0
    checksum_sha256: str | None = None
    content_type: str = "application/zip"


class ReportExportStorage(Protocol):
    backend: str

    def store_export(
        self,
        *,
        export_id: uuid.UUID,
        tenant_id: uuid.UUID,
        report_type: str,
        payload: bytes,
        filename: str,
        content_type: str = "application/zip",
    ) -> ExportStoreResult:
        ...

    def download_url(
        self,
        *,
        object_key: str,
        filename: str,
        content_type: str = "application/zip",
        ttl_seconds: int | None = None,
    ) -> str:
        ...

    def delete_export(self, *, object_key: str) -> None:
        ...


class FilesystemReportExportStorage:
    backend = "filesystem"

    def __init__(self, *, base_dir: str) -> None:
        self._base_dir = Path(base_dir)
        self._base_dir.mkdir(parents=True, exist_ok=True)

    def _path_for_export(self, export_id: uuid.UUID) -> Path:
        return self._base_dir / f"{export_id}.zip"

    def store_export(
        self,
        *,
        export_id: uuid.UUID,
        tenant_id: uuid.UUID,
        report_type: str,
        payload: bytes,
        filename: str,
        content_type: str = "application/zip",
    ) -> ExportStoreResult:
        path = self._path_for_export(export_id)
        path.write_bytes(payload)
        return ExportStoreResult(
            storage_backend=self.backend,
            file_path=str(path),
            file_size_bytes=len(payload),
            checksum_sha256=_sha256_hex(payload),
            content_type=content_type,
        )

    def download_url(
        self,
        *,
        object_key: str,
        filename: str,
        content_type: str = "application/zip",
        ttl_seconds: int | None = None,
    ) -> str:
        raise RuntimeError("filesystem backend does not provide external download URLs")

    def delete_export(self, *, object_key: str) -> None:
        # For filesystem backend we treat object_key as optional and skip delete if absent.
        return


class S3ReportExportStorage:
    backend = "s3"

    def __init__(
        self,
        *,
        endpoint: str,
        region: str,
        bucket: str,
        prefix: str,
        access_key_id: str,
        secret_access_key: str,
        default_presign_ttl_seconds: int,
    ) -> None:
        try:
            import boto3  # type: ignore[import-not-found]
        except Exception as exc:  # pragma: no cover - import error guard
            raise RuntimeError(
                "boto3 is required when REPORT_EXPORT_STORAGE_BACKEND=s3"
            ) from exc

        session = boto3.session.Session()
        self._client = session.client(
            "s3",
            endpoint_url=endpoint,
            region_name=region,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
        )
        self._bucket = bucket
        self._prefix = _normalize_prefix(prefix)
        self._default_presign_ttl_seconds = max(30, int(default_presign_ttl_seconds))

    def _object_key_for_export(
        self, *, export_id: uuid.UUID, tenant_id: uuid.UUID, report_type: str
    ) -> str:
        report_segment = (report_type or "compliance").strip().lower().replace(" ", "-")
        return f"{self._prefix}/{tenant_id}/{report_segment}/{export_id}.zip"

    def store_export(
        self,
        *,
        export_id: uuid.UUID,
        tenant_id: uuid.UUID,
        report_type: str,
        payload: bytes,
        filename: str,
        content_type: str = "application/zip",
    ) -> ExportStoreResult:
        object_key = self._object_key_for_export(
            export_id=export_id, tenant_id=tenant_id, report_type=report_type
        )
        self._client.put_object(
            Bucket=self._bucket,
            Key=object_key,
            Body=io.BytesIO(payload),
            ContentType=content_type,
        )
        return ExportStoreResult(
            storage_backend=self.backend,
            object_key=object_key,
            file_size_bytes=len(payload),
            checksum_sha256=_sha256_hex(payload),
            content_type=content_type,
        )

    def download_url(
        self,
        *,
        object_key: str,
        filename: str,
        content_type: str = "application/zip",
        ttl_seconds: int | None = None,
    ) -> str:
        ttl = max(30, int(ttl_seconds or self._default_presign_ttl_seconds))
        safe_filename = quote(filename, safe="")
        disposition = f"attachment; filename*=UTF-8''{safe_filename}"
        return str(
            self._client.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": object_key,
                    "ResponseContentDisposition": disposition,
                    "ResponseContentType": content_type,
                },
                ExpiresIn=ttl,
            )
        )

    def delete_export(self, *, object_key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=object_key)


@lru_cache(maxsize=1)
def get_report_export_storage() -> ReportExportStorage:
    backend = (settings.report_export_storage_backend or "filesystem").strip().lower()
    if backend == "s3":
        return S3ReportExportStorage(
            endpoint=str(settings.report_export_s3_endpoint or "").strip(),
            region=str(settings.report_export_s3_region or "us-sea-1").strip(),
            bucket=str(settings.report_export_s3_bucket or "").strip(),
            prefix=str(settings.report_export_s3_prefix or "reports").strip(),
            access_key_id=str(settings.report_export_s3_access_key_id or "").strip(),
            secret_access_key=str(settings.report_export_s3_secret_access_key or "").strip(),
            default_presign_ttl_seconds=settings.report_export_presign_ttl_seconds,
        )
    return FilesystemReportExportStorage(base_dir=settings.report_export_filesystem_dir)
