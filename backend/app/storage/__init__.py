from functools import lru_cache

from app.config import get_settings
from app.storage.base import StorageBackend


@lru_cache
def get_storage() -> StorageBackend:
    s = get_settings()
    if s.storage_backend == "azure":
        if not s.azure_storage_connection_string:
            raise RuntimeError("DOCINTEL_AZURE_STORAGE_CONNECTION_STRING is required")
        from app.storage.azure_blob import AzureBlobStorage

        return AzureBlobStorage(s.azure_storage_connection_string, s.azure_storage_container)
    from app.storage.local import LocalStorage

    return LocalStorage(s.local_storage_dir)


__all__ = ["StorageBackend", "get_storage"]
