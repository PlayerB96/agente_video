"""Almacenamiento externo de renders en Cloudflare R2 (compatible con S3 vía boto3)."""

import asyncio
import logging
from pathlib import Path
from typing import Any, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger(__name__)


class ObjectStorage(Protocol):
    """Contrato mínimo de almacenamiento de objetos para clips renderizados."""

    async def upload_file(self, local_path: Path, key: str, content_type: str = "video/mp4") -> str: ...

    async def delete_object(self, key: str) -> None: ...

    async def head_bucket(self) -> bool: ...


class R2Storage:
    """Cliente asíncrono (via asyncio.to_thread) sobre boto3 para Cloudflare R2."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        access_key_id: str,
        secret_access_key: str,
        bucket: str,
        public_base_url: str,
    ) -> None:
        self._bucket = bucket.strip()
        self._public_base_url = public_base_url.strip().rstrip("/")
        self._client: Any = boto3.client(
            "s3",
            endpoint_url=endpoint_url.strip().rstrip("/"),
            aws_access_key_id=access_key_id.strip(),
            aws_secret_access_key=secret_access_key.strip(),
            region_name="auto",
            config=Config(signature_version="s3v4"),
        )

    def public_url_for(self, key: str) -> str:
        clean_key = key.lstrip("/")
        return f"{self._public_base_url}/{clean_key}"

    async def upload_file(self, local_path: Path, key: str, content_type: str = "video/mp4") -> str:
        clean_key = key.lstrip("/")
        extra_args = {
            "ContentType": content_type,
            "CacheControl": "public, max-age=31536000, immutable",
        }
        await asyncio.to_thread(
            self._client.upload_file,
            str(local_path),
            self._bucket,
            clean_key,
            ExtraArgs=extra_args,
        )
        return self.public_url_for(clean_key)

    async def delete_object(self, key: str) -> None:
        clean_key = key.lstrip("/")
        try:
            await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=clean_key)
        except (BotoCoreError, ClientError) as exc:
            logger.warning("No se pudo eliminar %s de R2: %s", clean_key, exc)

    async def head_bucket(self) -> bool:
        try:
            await asyncio.to_thread(self._client.head_bucket, Bucket=self._bucket)
            return True
        except (BotoCoreError, ClientError):
            return False
