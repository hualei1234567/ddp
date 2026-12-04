"""推理结果对象读取适配器。"""

from __future__ import annotations

from app.domain.ingestion.errors import ObjectNotFoundError, ObjectStorageUnavailableError
from app.infrastructure.storage.s3 import S3MultipartStorage


class S3InferenceResultReader:
    """按大小上限读取事件图对象，不把对象存储细节带入应用层。"""

    def __init__(self, storage: S3MultipartStorage) -> None:
        self._storage = storage

    def read(self, object_key: str, *, max_bytes: int) -> bytes:
        size = self._storage.object_size(object_key)
        if size is None:
            raise ObjectNotFoundError("推理结果对象不存在")
        if size > max_bytes:
            raise ObjectStorageUnavailableError("推理结果对象超过读取上限")
        chunks: list[bytes] = []
        total = 0
        for chunk in self._storage.stream_object(object_key, chunk_size=1024 * 1024):
            total += len(chunk)
            if total > max_bytes:
                raise ObjectStorageUnavailableError("推理结果对象超过读取上限")
            chunks.append(chunk)
        if total != size:
            raise ObjectStorageUnavailableError("推理结果对象大小不一致")
        return b"".join(chunks)


__all__ = ["S3InferenceResultReader"]
