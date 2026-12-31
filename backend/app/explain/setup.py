"""Who writes and who checks: one person's choice, kept on their own computer."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from ..ai.provider import OpenAICompatibleProvider
from .providers import LocalOllamaProvider, PatientProvider
from .writing import save_text

Service = Literal["gemini", "openai", "compatible", "ollama"]
ADDRESSES = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openai": "https://api.openai.com/v1",
    "ollama": "http://127.0.0.1:11434",
}
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class SetupError(ValueError):
    """A choice that cannot work, in words for the person who made it."""


class SetupInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    service: Service
    writer_model: str = Field(min_length=1, max_length=200)
    checker_model: str = Field(default="", max_length=200)
    base_url: str = Field(default="", max_length=500)
    api_key: SecretStr | None = Field(default=None, max_length=4_000)


class SetupPublic(BaseModel):
    """What the page may show. The key is never part of it."""

    service: Service
    writer_model: str
    checker_model: str
    base_url: str
    key_hint: str | None
    local: bool


class _Stored(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: Service
    writer_model: str
    checker_model: str
    base_url: str
    sealed_key: str = ""
    key_hint: str | None = None


def is_local(url: str) -> bool:
    return urlparse(url).hostname in _LOCAL_HOSTS


def _address(choice: SetupInput) -> str:
    url = (choice.base_url if choice.service in {"compatible", "ollama"} else "") or ADDRESSES.get(choice.service, "")
    parts = urlparse(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise SetupError("Enter the service's full address, starting with https://.")
    if choice.service == "ollama" and not is_local(url):
        raise SetupError("Ollama must be running on this computer.")
    if parts.scheme == "http" and not is_local(url):
        raise SetupError("The address must start with https://, so your key is never sent unprotected.")
    url = url.rstrip("/")
    return url.removesuffix("/v1") if choice.service == "ollama" else url


class SetupStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.path = folder / "setup.json"
        self.key_path = folder / "secret.key"

    def _cipher(self) -> Fernet:
        """A random key only this user can read. It protects a copied settings file, not a computer someone else controls."""

        self.folder.mkdir(parents=True, exist_ok=True)
        try:
            handle = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(handle, "wb") as file:
                file.write(Fernet.generate_key())
        return Fernet(self.key_path.read_bytes())

    def _read(self) -> _Stored | None:
        return _Stored.model_validate_json(self.path.read_text(encoding="utf-8")) if self.path.exists() else None

    def _secret(self, stored: _Stored) -> str:
        if not stored.sealed_key:
            return ""
        try:
            return self._cipher().decrypt(stored.sealed_key.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError) as exc:
            raise SetupError("The saved key can no longer be read. Enter it again.") from exc

    def save(self, choice: SetupInput) -> SetupPublic:
        url = _address(choice)
        secret = choice.api_key.get_secret_value().strip() if choice.api_key else ""
        previous = self._read()
        # Keep the saved key only for the same address, so it can never be sent somewhere new by mistake.
        if not secret and previous and previous.base_url == url and previous.sealed_key:
            sealed, hint = previous.sealed_key, previous.key_hint
        elif secret:
            sealed, hint = self._cipher().encrypt(secret.encode("utf-8")).decode("ascii"), f"ends in {secret[-4:]}" if len(secret) > 12 else "saved"
        elif not is_local(url):
            raise SetupError("Enter your API key.")
        else:
            sealed, hint = "", None
        stored = _Stored(
            service=choice.service, writer_model=choice.writer_model, checker_model=choice.checker_model or choice.writer_model,
            base_url=url, sealed_key=sealed, key_hint=hint,
        )
        save_text(self.path, stored.model_dump_json(indent=2))
        self.path.chmod(0o600)
        return self._public(stored)

    @staticmethod
    def _public(stored: _Stored) -> SetupPublic:
        return SetupPublic(**stored.model_dump(exclude={"sealed_key"}), local=is_local(stored.base_url))

    def public(self) -> SetupPublic | None:
        stored = self._read()
        return self._public(stored) if stored else None

    def forget(self) -> None:
        self.path.unlink(missing_ok=True)
        self.key_path.unlink(missing_ok=True)

    def providers(self) -> tuple[OpenAICompatibleProvider, OpenAICompatibleProvider]:
        stored = self._read()
        if stored is None:
            raise SetupError("Choose an API key or a local model first.")
        kind = LocalOllamaProvider if stored.service == "ollama" else PatientProvider
        timeout = 1_800 if is_local(stored.base_url) else 300
        secret = self._secret(stored) or "local"
        writer, checker = (
            kind(api_key=secret, model=model, base_url=stored.base_url, timeout=timeout) for model in (stored.writer_model, stored.checker_model)
        )
        return writer, checker
