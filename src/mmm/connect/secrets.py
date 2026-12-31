"""Keys of the platforms. They never go in the configuration of a client or in the logs."""

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from mmm.connect.http import LoginError

AGENCY = "_agencia"


class SecretStore:
    """One small file for each owner and platform.

    On Windows each file is encrypted for the user of the computer: copied to another one,
    or opened by another user, it is useless. Elsewhere only the owner of the file can read it.
    """

    def __init__(self, folder: Path) -> None:
        """Keep the keys in ``folder``, which must be outside the repository."""
        self.folder = folder

    def _path(self, owner: str, platform: str) -> Path:
        if not re.fullmatch(r"_?[a-z0-9][a-z0-9_-]*", owner):
            raise ValueError("Cliente no válido")
        return self.folder / f"{owner}.{platform}"

    def load(self, owner: str, platform: str) -> dict[str, Any]:
        """Keys, or nothing if there are none."""
        path = self._path(owner, platform)
        if not path.is_file():
            return {}
        try:
            data: dict[str, Any] = json.loads(_open(path.read_bytes()))
        except (OSError, ValueError) as error:
            raise LoginError(
                "Las claves guardadas no se pueden leer en este ordenador. Conecta otra vez"
            ) from error
        return data

    def save(self, owner: str, platform: str, data: dict[str, Any]) -> None:
        """Replace the keys at once, so a power cut cannot leave half of them."""
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self._path(owner, platform)
        temporary = path.with_name(path.name + ".tmp")
        temporary.unlink(missing_ok=True)
        handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "wb") as file:
            file.write(_close(json.dumps(data).encode()))
        temporary.replace(path)

    def delete(self, owner: str, platform: str) -> None:
        """Forget the keys."""
        self._path(owner, platform).unlink(missing_ok=True)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = (("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char)))

    def _dpapi(name: str, content: bytes) -> bytes:
        source = ctypes.create_string_buffer(content, len(content))
        given = _Blob(len(content), ctypes.cast(source, ctypes.POINTER(ctypes.c_char)))
        made = _Blob()
        call = getattr(ctypes.WinDLL("crypt32", use_last_error=True), name)
        # 1: never show a window.
        if not call(ctypes.byref(given), None, None, None, None, 1, ctypes.byref(made)):
            raise OSError(ctypes.get_last_error(), "DPAPI")
        try:
            return ctypes.string_at(made.data, made.size)
        finally:
            free = ctypes.WinDLL("kernel32").LocalFree
            free.argtypes = [ctypes.c_void_p]
            free(ctypes.cast(made.data, ctypes.c_void_p))

    def _close(content: bytes) -> bytes:
        return _dpapi("CryptProtectData", content)

    def _open(content: bytes) -> bytes:
        return _dpapi("CryptUnprotectData", content)

else:

    def _close(content: bytes) -> bytes:
        return content

    def _open(content: bytes) -> bytes:
        return content
