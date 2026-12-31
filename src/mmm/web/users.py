"""People who can use the application online, and their passwords."""

import base64
import hashlib
import hmac
import re
import secrets
import threading
from pathlib import Path
from typing import Literal

from pydantic import Field

from mmm.config import StrictModel

Role = Literal["editor", "lector"]
MIN_LENGTH = 12
# Cost of checking a password: about 32 MB and a tenth of a second for each try.
N, R, P = 2**15, 8, 1


class User(StrictModel):
    """A person. The password itself is never kept."""

    role: Role = "editor"
    # Clients that the person can see. None means all of them.
    clients: list[str] | None = None
    salt: str
    digest: str


class Users(StrictModel):
    """Everybody."""

    users: dict[str, User] = Field(default_factory=dict)


def digest(password: str, salt: str) -> str:
    """Slow fingerprint of a password."""
    made = hashlib.scrypt(
        password.encode(), salt=base64.b64decode(salt), n=N, r=R, p=P, maxmem=2**26, dklen=32
    )
    return base64.b64encode(made).decode()


class UserStore:
    """File with the people, next to the settings of the clients and never versioned."""

    def __init__(self, root: Path) -> None:
        """Use the usual place inside the folder with the data."""
        self.path = root.resolve() / "config" / "clients" / "_acceso" / "usuarios.json"
        self._lock = threading.Lock()

    def load(self) -> dict[str, User]:
        """People by name."""
        if not self.path.is_file():
            return {}
        return Users.model_validate_json(self.path.read_text(encoding="utf-8")).users

    def _save(self, users: dict[str, User]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.touch(mode=0o600)
        temporary.write_text(Users(users=users).model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(self.path)

    def add(self, name: str, role: Role, clients: list[str] | None = None) -> str:
        """Create a person and return the password made for them."""
        name = plain_name(name)
        if clients is not None and role != "lector":
            raise ValueError("Solo se puede limitar a unos clientes a quien no puede cambiar nada")
        with self._lock:
            users = self.load()
            if name in users:
                raise ValueError(f"Ya existe «{name}»")
            password = secrets.token_urlsafe(15)
            salt = _salt()
            users[name] = User(role=role, clients=clients, salt=salt, digest=digest(password, salt))
            self._save(users)
        return password

    def change_password(self, name: str, password: str | None = None) -> str:
        """Put a password, or make one, and return it. Open sessions stop working."""
        name = plain_name(name)
        if password is not None and not MIN_LENGTH <= len(password) <= 200:
            raise ValueError(f"La contraseña debe tener al menos {MIN_LENGTH} caracteres")
        password = password or secrets.token_urlsafe(15)
        with self._lock:
            users = self.load()
            if name not in users:
                raise ValueError(f"No existe «{name}»")
            salt = _salt()
            users[name] = users[name].model_copy(
                update={"salt": salt, "digest": digest(password, salt)}
            )
            self._save(users)
        return password

    def remove(self, name: str) -> None:
        """Take the access away at once."""
        name = plain_name(name)
        with self._lock:
            users = self.load()
            if users.pop(name, None) is None:
                raise ValueError(f"No existe «{name}»")
            self._save(users)

    def check(self, name: str, password: str) -> User | None:
        """The person, if the password is right. It takes the same time if nobody has the name."""
        user = self.load().get(name.strip().lower())
        salt, expected = (user.salt, user.digest) if user else (_NOBODY, "")
        right = hmac.compare_digest(digest(password[:200], salt), expected)
        return user if right else None


def plain_name(name: str) -> str:
    """Name to log in with, such as an email."""
    name = name.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._@+-]{1,79}", name):
        raise ValueError("El usuario solo puede tener letras sin acentos, números y . _ - + @")
    return name


def _salt() -> str:
    return base64.b64encode(secrets.token_bytes(16)).decode()


_NOBODY = _salt()
