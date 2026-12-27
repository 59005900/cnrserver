from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSIONS = ROOT / "versions"
DEFAULT_VERSION = "8.2.0"


@dataclass(frozen=True)
class VersionDefinition:
    id: str
    status: str
    profile: str
    app_version: str
    app_id: str
    patch_profile: str
    seeds: Path
    catalog_path: Path
    map_zip: Path
    descriptors: Path
    messages: Path
    errors: Path
    entities: tuple[Path, ...]


def load_version(version: str | None = None) -> VersionDefinition:
    name = DEFAULT_VERSION if version is None else version
    if not isinstance(name, str) or not re.fullmatch(r"[0-9]+(?:[.][0-9]+){2}", name):
        raise ValueError(f"Invalid game version {name!r}")
    path = VERSIONS / name / "version.toml"
    if not path.is_file():
        raise ValueError(f"Unknown game version {name!r}. Use --list-versions to see installed definitions.")
    with path.open("rb") as file:
        raw = tomllib.load(file)

    schema = {"version": {"id", "status", "profile"}, "data": {"seeds", "catalog", "maps", "descriptors"},
              "kbe": {"messages", "errors", "entities"}, "photon": {"app_version", "app_id"},
              "client": {"patch_profile"}}
    for section, values in raw.items():
        if section not in schema or not isinstance(values, dict) or set(values) - schema[section]:
            raise ValueError(f"{path}: invalid section or keys in [{section}]")

    def string(section: str, key: str) -> str:
        value = raw.get(section, {}).get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{path}: expected a string for {section}.{key}")
        return value

    if string("version", "id") != name:
        raise ValueError(f"{path}: version.id must match directory {name}")
    profile = string("version", "profile")
    status = string("version", "status")
    if profile != "modern" or status not in ("supported", "experimental"):
        raise ValueError(f"{path}: invalid profile {profile!r} or status {status!r}")

    def resource(value: str) -> Path:
        if not isinstance(value, str) or not value.strip() or not (ROOT / value).resolve().is_relative_to(ROOT):
            raise ValueError(f"{path}: invalid resource path {value!r}")
        return ROOT / value

    entities = raw.get("kbe", {}).get("entities")
    if not isinstance(entities, list) or not entities:
        raise ValueError(f"{path}: kbe.entities must be a nonempty list")
    return VersionDefinition(
        id=name, status=status, profile=profile,
        app_version=string("photon", "app_version"),
        app_id=string("photon", "app_id"),
        patch_profile=string("client", "patch_profile"),
        messages=resource(string("kbe", "messages")),
        errors=resource(string("kbe", "errors")),
        entities=tuple(resource(item) for item in entities),
        seeds=resource(string("data", "seeds")),
        catalog_path=resource(string("data", "catalog")),
        map_zip=resource(string("data", "maps")),
        descriptors=resource(string("data", "descriptors")),
    )


def list_versions() -> list[VersionDefinition]:
    return [load_version(p.parent.name) for p in sorted(VERSIONS.glob("*/version.toml"))]
