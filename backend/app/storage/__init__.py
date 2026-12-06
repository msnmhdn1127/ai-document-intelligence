from functools import lru_cache

from app.config import get_settings
from app.storage.base import StorageBackend


@lru_cache
def get_storage() -> StorageBackend:
    s = get_settings()
    if s.storage_backend == "azure":
        if not (s.azure_storage_connection_string or s.azure_storage_account_url):
            raise RuntimeError(
                "set DOCINTEL_AZURE_STORAGE_CONNECTION_STRING or DOCINTEL_AZURE_STORAGE_ACCOUNT_URL"
            )
        from app.storage.azure_blob import AzureBlobStorage

        return AzureBlobStorage(
            s.azure_storage_container,
            connection_string=s.azure_storage_connection_string,
            account_url=s.azure_storage_account_url,
        )
    from app.storage.local import LocalStorage

    return LocalStorage(s.local_storage_dir)


__all__ = ["StorageBackend", "get_storage"]
