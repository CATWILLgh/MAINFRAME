#!/usr/bin/env python3
"""Bounded, read-only Python package reconnaissance."""

from __future__ import annotations

import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11 or an intentionally minimal runtime.
    tomllib = None  # type: ignore[assignment]


MAX_FILE_BYTES = 1024 * 1024
MAX_REQUIREMENTS_FILES = 16
MAX_SCRIPT_NAMES = 48


def fail(message: str) -> int:
    print(f"mainframe-python-backend recon: {message}", file=sys.stderr)
    return 2


def repository_boundary(root: Path) -> Path:
    current = root
    while True:
        if (current / ".git").exists():
            return current
        if current.parent == current:
            return root
        current = current.parent


def relative(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root)) or "."
    except ValueError:
        return str(path)


def read_project_file(path: Path, boundary: Path) -> bytes:
    target = path.resolve(strict=True)
    if not target.is_relative_to(boundary):
        raise ValueError("resolves outside the project")
    original = target.lstat()
    if not stat.S_ISREG(original.st_mode):
        raise ValueError("not a regular file")
    if original.st_size > MAX_FILE_BYTES:
        raise ValueError("size limit exceeded")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(target, flags), "rb") as handle:
        opened = os.fstat(handle.fileno())
        if (not stat.S_ISREG(opened.st_mode) or not os.path.samestat(original, opened)
                or target.resolve(strict=True) != target):
            raise ValueError("file changed during inspection")
        data = handle.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("size limit exceeded")
    return data


def read_input(path: Path, boundary: Path, limitations: list[str]) -> bytes | None:
    try:
        return read_project_file(path, boundary)
    except ValueError as error:
        limitations.append(f"{path.name}: {error}")
    except (OSError, RuntimeError):
        limitations.append(f"{path.name} could not be read")
    return None


NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*")


def dependency_name(specifier: Any) -> str | None:
    if not isinstance(specifier, str):
        return None
    line = specifier.strip()
    if not line or line.startswith(("#", "-", "git+", "http://", "https://")):
        return None
    match = NAME_RE.match(line)
    return match.group(0).lower().replace("_", "-") if match else None


def add_list(target: set[str], values: Any) -> None:
    if isinstance(values, list):
        for value in values:
            name = dependency_name(value)
            if name:
                target.add(name)


def add_keys(target: set[str], values: Any, *, omit: set[str] | None = None) -> None:
    if not isinstance(values, dict):
        return
    omitted = omit or set()
    for value in values:
        if isinstance(value, str) and value.lower() not in omitted:
            name = dependency_name(value)
            if name:
                target.add(name)


def collect_pyproject(data: dict[str, Any], limitations: list[str]) -> tuple[set[str], dict[str, Any]]:
    dependencies: set[str] = set()
    project = data.get("project") if isinstance(data.get("project"), dict) else {}
    tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}

    add_list(dependencies, project.get("dependencies"))
    optional = project.get("optional-dependencies")
    if isinstance(optional, dict):
        for values in optional.values():
            add_list(dependencies, values)

    groups = data.get("dependency-groups")
    if isinstance(groups, dict):
        for values in groups.values():
            if not isinstance(values, list):
                continue
            for value in values:
                if isinstance(value, str):
                    name = dependency_name(value)
                    if name:
                        dependencies.add(name)
                elif isinstance(value, dict) and "include-group" in value:
                    limitations.append("dependency-group includes were not expanded")
                    continue
                else:
                    limitations.append("an unsupported dependency-group item was omitted")

    poetry = tool.get("poetry") if isinstance(tool.get("poetry"), dict) else {}
    add_keys(dependencies, poetry.get("dependencies"), omit={"python"})
    add_keys(dependencies, poetry.get("dev-dependencies"), omit={"python"})
    poetry_groups = poetry.get("group")
    if isinstance(poetry_groups, dict):
        for group in poetry_groups.values():
            if isinstance(group, dict):
                add_keys(dependencies, group.get("dependencies"), omit={"python"})

    pdm = tool.get("pdm") if isinstance(tool.get("pdm"), dict) else {}
    pdm_dev = pdm.get("dev-dependencies")
    if isinstance(pdm_dev, dict):
        for values in pdm_dev.values():
            add_list(dependencies, values)

    script_names: set[str] = set()
    for section in (project, poetry):
        scripts = section.get("scripts", {})
        if not isinstance(scripts, dict):
            limitations.append("invalid script table omitted")
            continue
        # Console entry points retain case and punctuation, unlike dependencies.
        names = {name for name in scripts if re.fullmatch(r"[A-Za-z0-9_.+-]{1,128}", name)}
        script_names.update(names)
        if len(names) != len(scripts) or len(script_names) > MAX_SCRIPT_NAMES:
            limitations.append("some script names omitted")

    requires_python = project.get("requires-python")
    if requires_python is not None and (
        not isinstance(requires_python, str)
        or not re.fullmatch(r"[A-Za-z0-9*~^<>=!|,. _+()-]{1,256}", requires_python)
    ):
        limitations.append("invalid or oversized requires-python omitted")
        requires_python = None

    known_tools = {
        "basedpyright", "black", "coverage", "hatch", "mypy", "pdm",
        "poetry", "pyright", "pytest", "ruff", "setuptools", "tox", "uv",
    }
    tool_names = sorted(name for name in tool if isinstance(name, str) and name in known_tools)
    return dependencies, {
        "requires_python": requires_python,
        "script_names": sorted(script_names)[:MAX_SCRIPT_NAMES],
        "configured_tools": tool_names,
    }


def collect_requirements(files: list[Path], boundary: Path, limitations: list[str]) -> set[str]:
    dependencies: set[str] = set()
    for path in files:
        source = read_input(path, boundary, limitations)
        if source is None:
            continue
        for line in source.decode("utf-8", errors="replace").splitlines():
            name = dependency_name(line)
            if name:
                dependencies.add(name)
    return dependencies


SIGNALS: dict[str, dict[str, tuple[str, ...]]] = {
    "frameworks": {
        "fastapi": ("fastapi",), "django": ("django",), "flask": ("flask",),
        "litestar": ("litestar",), "starlette": ("starlette",), "sanic": ("sanic",),
    },
    "data_access": {
        "sqlalchemy": ("sqlalchemy",), "sqlmodel": ("sqlmodel",), "django-orm": ("django",),
        "tortoise-orm": ("tortoise-orm",), "peewee": ("peewee",), "psycopg": ("psycopg", "psycopg2", "psycopg2-binary"),
        "asyncpg": ("asyncpg",), "mysql": ("pymysql", "mysqlclient"), "mongodb": ("pymongo", "motor"),
    },
    "validation_api": {
        "pydantic": ("pydantic",), "marshmallow": ("marshmallow",), "django-rest-framework": ("djangorestframework",),
        "flask-smorest": ("flask-smorest",), "connexion": ("connexion",), "graphql": ("strawberry-graphql", "graphene"),
    },
    "auth": {
        "authlib": ("authlib",), "pyjwt": ("pyjwt",), "python-jose": ("python-jose",),
    },
    "migrations": {
        "alembic": ("alembic",), "django": ("django",), "flask-migrate": ("flask-migrate",),
    },
    "workers": {
        "celery": ("celery",), "arq": ("arq",), "taskiq": ("taskiq",), "dramatiq": ("dramatiq",),
        "rq": ("rq",), "huey": ("huey",),
    },
    "realtime": {
        "django-channels": ("channels",), "socketio": ("python-socketio", "flask-socketio"), "websockets": ("websockets",),
    },
    "storage_cache": {
        "redis": ("redis",), "memcached": ("pymemcache",), "cachetools": ("cachetools",),
        "s3": ("boto3", "aioboto3"), "minio": ("minio",),
    },
    "outbound": {
        "httpx": ("httpx",), "requests": ("requests",), "aiohttp": ("aiohttp",),
    },
    "observability": {
        "opentelemetry": ("opentelemetry-api", "opentelemetry-sdk"), "structlog": ("structlog",),
        "sentry": ("sentry-sdk",), "prometheus": ("prometheus-client",),
    },
    "testing": {
        "pytest": ("pytest",), "pytest-asyncio": ("pytest-asyncio",), "hypothesis": ("hypothesis",),
        "testcontainers": ("testcontainers",), "factory-boy": ("factory-boy",),
    },
    "type_checking": {
        "mypy": ("mypy",), "pyright": ("pyright",), "basedpyright": ("basedpyright",), "ty": ("ty",),
    },
}


def detected_signals(dependencies: set[str]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for category, candidates in SIGNALS.items():
        result[category] = sorted(
            label for label, names in candidates.items() if any(name in dependencies for name in names)
        )
    return result


def nearest_lockfile(root: Path, boundary: Path) -> dict[str, str] | None:
    candidates = (
        ("uv", "uv.lock"), ("poetry", "poetry.lock"), ("pdm", "pdm.lock"),
        ("pipenv", "Pipfile.lock"), ("pylock", "pylock.toml"),
    )
    current = root
    while True:
        for manager, filename in candidates:
            path = current / filename
            if path.is_file():
                return {"manager": manager, "path_from_package_root": relative(root, path)}
        if current == boundary or current.parent == current:
            return None
        current = current.parent


def main() -> int:
    if len(sys.argv) != 2:
        return fail("usage: python3 recon.py <package-root>")

    try:
        root = Path(sys.argv[1]).resolve()
    except (OSError, RuntimeError):
        return fail("package root is unavailable")
    if not root.exists():
        return fail(f"package root does not exist: {root}")
    if not root.is_dir():
        return fail(f"package root is not a directory: {root}")

    boundary = repository_boundary(root)
    pyproject = root / "pyproject.toml"
    pyproject_present = pyproject.exists() or pyproject.is_symlink()
    requirements = sorted(root.glob("requirements*.txt"))
    requirement_files = requirements[:MAX_REQUIREMENTS_FILES]
    manifests = [name for name in ("setup.py", "setup.cfg", "Pipfile") if (root / name).is_file()]
    manifests.extend(path.name for path in requirement_files)
    if pyproject_present:
        manifests.append(pyproject.name)
    if not manifests:
        return fail(f"no recognized Python package manifest found in: {root}")

    limitations: list[str] = []
    if len(requirements) > MAX_REQUIREMENTS_FILES:
        limitations.append("requirements file count limit exceeded")
    manifest_errors: list[str] = []
    dependencies: set[str] = set()
    metadata: dict[str, Any] = {"requires_python": None, "script_names": [], "configured_tools": []}
    pyproject_state = "absent"

    if pyproject_present:
        if tomllib is None:
            pyproject_state = "unparsed"
            limitations.append("tomllib is unavailable; TOML content was not parsed")
        else:
            data = read_input(pyproject, boundary, limitations)
            if data is None:
                pyproject_state = "unavailable"
            else:
                try:
                    manifest = tomllib.loads(data.decode("utf-8"))
                except ValueError as error:
                    pyproject_state = "invalid"
                    manifest_errors.append(f"{pyproject.name} could not be parsed: {type(error).__name__}")
                else:
                    pyproject_state = "parsed"
                    dependencies, metadata = collect_pyproject(manifest, limitations)

    dependencies.update(collect_requirements(requirement_files, boundary, limitations))

    entrypoints = [
        path for path in ("manage.py", "app.py", "main.py", "wsgi.py", "asgi.py", "src/app.py", "src/main.py")
        if (root / path).is_file()
    ]
    config_files = [
        path for path in ("mypy.ini", "pyrightconfig.json", "ruff.toml", "pytest.ini", "tox.ini")
        if (root / path).is_file()
    ]

    status = "invalid" if manifest_errors else "partial" if limitations else "complete"
    report = {
        "status": status,
        "package_root": str(root),
        "repository_boundary": str(boundary),
        "manifests_present": sorted(manifests),
        "pyproject": {"status": pyproject_state, "parser": "tomllib" if tomllib is not None else None},
        "package_management": {
            "nearest_lockfile": nearest_lockfile(root, boundary),
            "requirements_files": [path.name for path in requirement_files],
        },
        "runtime": {
            "requires_python": metadata["requires_python"],
            "entrypoint_files_present": entrypoints,
            "configuration_files_present": config_files,
            "configured_tool_names": metadata["configured_tools"],
            "declared_script_names": metadata["script_names"],
        },
        "signals": detected_signals(dependencies),
        "manifest_errors": manifest_errors,
        "limitations": sorted(set(limitations)),
        "evidence_limits": [
            "verify installed versions and active imports separately",
            "dependency versions, URLs, requirement lines, and script bodies omitted",
            "verify the served entrypoint and effective configuration separately",
            "application code was not imported or executed",
            "environment variables, secrets, network resources, and runtime services were not inspected",
        ],
    }
    print(json.dumps(report, separators=(",", ":"), sort_keys=True))
    return 1 if manifest_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
