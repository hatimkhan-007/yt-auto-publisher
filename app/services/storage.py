"""File storage backends: Cloudflare R2 (S3 compatible) with a local disk fallback."""
import shutil
from abc import ABC, abstractmethod
from pathlib import Path

from flask import Flask, current_app, redirect, send_file


class StorageBackend(ABC):
    @abstractmethod
    def save(self, fileobj, key: str, content_type: str) -> None: ...

    @abstractmethod
    def download_to(self, key: str, destination: str) -> None: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    @abstractmethod
    def serve(self, key: str, content_type: str | None = None): ...


class LocalStorage(StorageBackend):
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise ValueError("Invalid storage key.")
        return path

    def save(self, fileobj, key: str, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as out:
            shutil.copyfileobj(fileobj, out)

    def download_to(self, key: str, destination: str) -> None:
        shutil.copyfile(self._path(key), destination)

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def serve(self, key: str, content_type: str | None = None):
        return send_file(self._path(key), mimetype=content_type, conditional=True)


class R2Storage(StorageBackend):
    def __init__(self, account_id: str, access_key: str, secret_key: str, bucket: str,
                 expires_in: int = 3600):
        import boto3
        from botocore.config import Config as BotoConfig

        self.bucket = bucket
        self.expires_in = expires_in
        self.client = boto3.client(
            "s3",
            endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="auto",
            config=BotoConfig(signature_version="s3v4"),
        )

    def save(self, fileobj, key: str, content_type: str) -> None:
        self.client.upload_fileobj(
            fileobj, self.bucket, key, ExtraArgs={"ContentType": content_type}
        )

    def download_to(self, key: str, destination: str) -> None:
        self.client.download_file(self.bucket, key, destination)

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def serve(self, key: str, content_type: str | None = None):
        url = self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=self.expires_in,
        )
        return redirect(url)


def init_storage(app: Flask) -> None:
    cfg = app.config
    if all(cfg.get(k) for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID",
                                 "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME")):
        backend: StorageBackend = R2Storage(
            cfg["R2_ACCOUNT_ID"], cfg["R2_ACCESS_KEY_ID"], cfg["R2_SECRET_ACCESS_KEY"],
            cfg["R2_BUCKET_NAME"], cfg["PRESIGNED_URL_SECONDS"],
        )
        app.logger.info("Using Cloudflare R2 bucket %s for file storage.", cfg["R2_BUCKET_NAME"])
    else:
        backend = LocalStorage(cfg["LOCAL_STORAGE_PATH"])
        app.logger.warning("R2 is not configured; using local disk storage.")
    app.extensions["storage"] = backend


def get_storage() -> StorageBackend:
    return current_app.extensions["storage"]
