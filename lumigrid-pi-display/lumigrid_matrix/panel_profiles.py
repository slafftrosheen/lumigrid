"""Named panel wiring presets, stored independently of the active configuration.

Profiles contain geometry and driver settings only. Their stored backend and
confirmation are deliberately neutral: loading a profile is a draft operation,
and cannot itself authorize or initialize physical output.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
from typing import Annotated, Literal
import uuid

from pydantic import Field, ValidationError, field_validator, model_validator

from .config import ConfigStore, PanelConfig, SettingsModel

MAX_PROFILES = 16
MAX_PROFILE_BYTES = 262144
ProfileId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Revision = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class ProfileError(ValueError):
    pass


class ProfileNotFound(ProfileError):
    pass


class ProfileStorageError(OSError):
    pass


class ProfileConflict(ProfileError):
    def __init__(self, actual_revision: str):
        super().__init__("Panel profiles changed in another session; reload the list before saving.")
        self.actual_revision = actual_revision


class ProfileFields(SettingsModel):
    name: Annotated[str, Field(min_length=1, max_length=64)]
    notes: Annotated[str, Field(max_length=240)] = ""
    panels: PanelConfig

    @field_validator("name")
    @classmethod
    def readable_name(cls, value: str) -> str:
        value = value.strip()
        if not value or any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise ValueError("give the profile a name without control characters")
        return value

    @field_validator("notes")
    @classmethod
    def tidy_notes(cls, value: str) -> str:
        return value.strip()

    @field_validator("panels", mode="before")
    @classmethod
    def neutral_output(cls, value: object) -> dict:
        if isinstance(value, PanelConfig):
            value = value.model_dump(mode="python")
        if not isinstance(value, dict):
            raise ValueError("panels must contain panel configuration fields")
        return {**value, "backend": "simulator", "confirmed": False}


class PanelProfile(ProfileFields):
    id: ProfileId


class ProfileWrite(ProfileFields):
    revision: Revision
    id: ProfileId | None = None


class ProfileDelete(SettingsModel):
    revision: Revision
    id: ProfileId


class ProfileCollection(SettingsModel):
    schema_version: Literal[1] = 1
    profiles: Annotated[list[PanelProfile], Field(max_length=MAX_PROFILES)] = Field(default_factory=list)

    @field_validator("schema_version", mode="before")
    @classmethod
    def integer_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("schema_version must be integer 1")
        return value

    @model_validator(mode="after")
    def unique_profiles(self) -> ProfileCollection:
        if len({profile.id for profile in self.profiles}) != len(self.profiles):
            raise ValueError("profile IDs must be unique")
        if len({profile.name.casefold() for profile in self.profiles}) != len(self.profiles):
            raise ValueError("profile names must be unique")
        return self


class PanelProfileStore:
    """Bounded JSON storage with the same file-lock/replace boundary as config."""

    def __init__(self, path: Path):
        # Reuse the established internal persistence primitives, without using
        # ConfigStore's AppConfig-specific readers or save operations.
        self._file = ConfigStore(path)
        self.path = self._file.path

    @classmethod
    def for_config(cls, config_path: Path) -> PanelProfileStore:
        path = Path(config_path)
        return cls(path.with_name(f"{path.stem}.panel-profiles.json"))

    @staticmethod
    def _serialize(collection: ProfileCollection) -> bytes:
        raw = (json.dumps(collection.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
        if len(raw) > MAX_PROFILE_BYTES:
            raise ProfileError("Panel profiles exceed the storage limit")
        return raw

    def _read_locked(self) -> tuple[ProfileCollection, bytes]:
        try:
            descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            with os.fdopen(descriptor, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ProfileStorageError("Invalid panel profile file")
                if info.st_size > MAX_PROFILE_BYTES:
                    raise ProfileStorageError("Panel profile file exceeds the size limit")
                raw = stream.read(MAX_PROFILE_BYTES + 1)
        except FileNotFoundError:
            collection = ProfileCollection()
            raw = self._serialize(collection)
            self._file._write_locked(raw)
            return collection, raw
        if len(raw) > MAX_PROFILE_BYTES:
            raise ProfileStorageError("Panel profile file exceeds the size limit")
        try:
            return ProfileCollection.model_validate_json(raw), raw
        except ValidationError as exc:
            raise ProfileStorageError("Saved panel profiles are invalid") from exc

    def snapshot(self) -> tuple[ProfileCollection, str]:
        with self._file._locked():
            collection, raw = self._read_locked()
            return collection, self._file._revision(raw)

    def save(self, change: ProfileWrite) -> tuple[ProfileCollection, str]:
        # Revalidate even models altered through model_copy or assignment.
        change = ProfileWrite.model_validate(change.model_dump(mode="python"))
        with self._file._locked():
            current, raw = self._read_locked()
            actual = self._file._revision(raw)
            if actual != change.revision:
                raise ProfileConflict(actual)
            existing = next((index for index, profile in enumerate(current.profiles) if profile.id == change.id), None)
            if change.id is not None and existing is None:
                raise ProfileNotFound("This panel profile no longer exists; reload the list.")
            if change.id is None and len(current.profiles) >= MAX_PROFILES:
                raise ProfileError(f"Keep at most {MAX_PROFILES} panel profiles; remove one before adding another.")
            if any(profile.name.casefold() == change.name.casefold() and profile.id != change.id for profile in current.profiles):
                raise ProfileError("A panel profile with this name already exists.")
            profile = PanelProfile.model_validate({
                **change.model_dump(mode="python", exclude={"revision", "id"}),
                "id": change.id or uuid.uuid4().hex,
            })
            if existing is None:
                current.profiles.append(profile)
            else:
                current.profiles[existing] = profile
            validated = ProfileCollection.model_validate(current.model_dump(mode="python"))
            updated = self._serialize(validated)
            if updated != raw:
                self._file._write_locked(updated)
            return validated, self._file._revision(updated)

    def delete(self, change: ProfileDelete) -> tuple[ProfileCollection, str]:
        change = ProfileDelete.model_validate(change.model_dump(mode="python"))
        with self._file._locked():
            current, raw = self._read_locked()
            actual = self._file._revision(raw)
            if actual != change.revision:
                raise ProfileConflict(actual)
            if not any(profile.id == change.id for profile in current.profiles):
                raise ProfileNotFound("This panel profile no longer exists; reload the list.")
            current.profiles = [profile for profile in current.profiles if profile.id != change.id]
            updated = self._serialize(current)
            self._file._write_locked(updated)
            return current, self._file._revision(updated)
