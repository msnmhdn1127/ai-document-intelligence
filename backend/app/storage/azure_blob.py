from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.storage.blob import BlobServiceClient, ContentSettings

from app.storage.base import StorageBackend


class AzureBlobStorage(StorageBackend):
    def __init__(
        self,
        container: str,
        connection_string: str | None = None,
        account_url: str | None = None,
    ):
        if connection_string:
            service = BlobServiceClient.from_connection_string(connection_string)
        elif account_url:
            from azure.identity import DefaultAzureCredential

            service = BlobServiceClient(account_url, credential=DefaultAzureCredential())
        else:
            raise ValueError("Azure storage needs a connection string or an account URL")
        self.container = service.get_container_client(container)
        try:
            self.container.create_container()
        except ResourceExistsError:
            pass

    def put(self, key: str, data: bytes, content_type: str | None = None) -> str:
        settings = ContentSettings(content_type=content_type) if content_type else None
        self.container.upload_blob(key, data, overwrite=True, content_settings=settings)
        return key

    def get(self, key: str) -> bytes:
        return self.container.download_blob(key).readall()

    def delete(self, key: str) -> None:
        try:
            self.container.delete_blob(key)
        except ResourceNotFoundError:
            pass

    def exists(self, key: str) -> bool:
        return self.container.get_blob_client(key).exists()
