"""Persistent dashboard credentials and password-backed browser sign-in."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile

DEFAULT_PASSWORD = "lumigrid1234!"
TOKEN_PATTERN = r"^[A-Za-z0-9._~+/-]{24,128}$"


def _password_hash(password: str, salt: bytes) -> str:
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + digest.hex()


@dataclass(frozen=True)
class AccessCredentials:
    token: str
    password_hash: str = ""

    @classmethod
    def load(cls, path: Path, fallback_token: str, *, default_password: bool = False):
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        except FileNotFoundError:
            if not default_password or not fallback_token:
                return cls(fallback_token)
            salt = hashlib.sha256(b"LumiGrid default password\0" + fallback_token.encode()).digest()[:16]
            return cls(fallback_token, _password_hash(DEFAULT_PASSWORD, salt))
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077:
                raise ValueError("Unsafe dashboard credential file")
            raw = source.read(4097)
        try:
            data = json.loads(raw) if len(raw) <= 4096 else None
            if (
                not isinstance(data, dict)
                or data.keys() != {"token", "password_hash"}
                or not isinstance(data["token"], str)
                or not 24 <= len(data["token"]) <= 128
                or not isinstance(data["password_hash"], str)
                or not re.fullmatch(r"(?:[a-f0-9]{160})?", data["password_hash"])
            ):
                raise ValueError
            return cls(**data)
        except (ValueError, UnicodeError):
            raise ValueError("Invalid dashboard credential file") from None

    def save(self, path: Path) -> None:
        fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".access-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as target:
                json.dump(asdict(self), target)
                target.flush()
                os.fsync(target.fileno())
            os.replace(temporary, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def changed(self, token: str | None, password: str | None):
        digest = self.password_hash if password is None else _password_hash(password, secrets.token_bytes(16))
        return AccessCredentials(self.token if token is None else token, digest)

    def matches_token(self, credential: str) -> bool:
        return bool(self.token) and hmac.compare_digest(self.token.encode(), credential.encode())

    def matches_password(self, password: str) -> bool:
        if not self.password_hash:
            return False
        salt = bytes.fromhex(self.password_hash[:32])
        return hmac.compare_digest(self.password_hash, _password_hash(password, salt))

    def session(self) -> str:
        digest = hmac.digest(self.token.encode(), b"LumiGrid browser session\0" + self.password_hash.encode(), "sha256")
        return "session:" + digest.hex()

    def authorizes(self, credential: str) -> bool:
        return self.matches_token(credential) or (
            bool(self.password_hash) and hmac.compare_digest(self.session().encode(), credential.encode())
        )


def credentials_path(config: Path) -> Path:
    return config.with_name(f".{config.name}.access.json")
