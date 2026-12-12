"""File storage for users' photos and generated try-on images.

Interface + a local-disk implementation for development. Supabase Storage (private bucket,
signed URLs) plugs in later behind the same interface.

DEV ONLY: local files are served at /files/<key> to anyone who knows the URL. Keys contain
random UUIDs so they can't be guessed, but this is not private storage. Don't put real users'
photos here in production.
"""

from pathlib import Path
from typing import Protocol


class Storage(Protocol):
    def save(self, key: str, data: bytes) -> str: ...
    def url(self, key: str) -> str: ...
    def local_path(self, key: str) -> Path: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: Path, base_url: str):
        self.root = root
        self.base_url = base_url.rstrip("/")
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("storage key escapes the storage root")
        return path

    def save(self, key: str, data: bytes) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def url(self, key: str) -> str:
        return f"{self.base_url}/files/{key}"

    def local_path(self, key: str) -> Path:
        return self._path(key)

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
