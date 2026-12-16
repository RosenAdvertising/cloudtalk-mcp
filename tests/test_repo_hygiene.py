"""Release metadata, the pinned contract body and wording across the repository."""

from __future__ import annotations

import json
import os
import re
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import test_gold_standard_contract as contract

import cloudtalk_mcp
from cloudtalk_mcp import server

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_FILE = "tests/test_gold_standard_contract.py"
SHARED_BODY_SHA256 = "7c350d7b9ab90aa163e6f971b3d1e1d46532f301ef8c30174afccd96fc092b1c"
MARKER = b"# ----- Shared contract below this line -----\n"
SKIPPED_FOLDERS = {"__pycache__", "build", "dist", "node_modules", "venv", "env"}
# The fourth client name is reserved for its setup instructions in the README.
TOML_CLIENT_SHA256 = "57de4cf40144bdf7d00010f2f5557a7d642c2b9705309bfade167dd313e2ca93"


def repository_text_files():
    # Prune local environments and Git metadata before walking their contents.
    # A linked worktree has a .git file instead of a directory.
    for root, folders, files in os.walk(ROOT):
        folders[:] = [
            name
            for name in folders
            if (not name.startswith(".") or name == ".github")
            and name not in SKIPPED_FOLDERS
            and not name.endswith(".egg-info")
            and not name.startswith("pytest-of-")
        ]
        for name in files:
            if name.startswith(".") and name not in {
                ".env.example",
                ".gitleaksignore",
                ".pre-commit-config.yaml",
            }:
                continue
            path = Path(root) / name
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(ROOT).as_posix()
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if relative == CONTRACT_FILE:
                # The immutable body contains the patterns it tests.
                text = text.partition(MARKER.decode())[0]
            if relative == "README.md":
                before, _, rest = text.partition("## Connect a client\n")
                setup, _, after = rest.partition("## Verify\n")
                client = re.findall(r"(?m)^### (.+)$", setup)[-1]
                assert sha256(client.lower().encode()).hexdigest() == TOML_CLIENT_SHA256
                setup = setup.replace(f"### {client}\n", "### client\n", 1)
                setup = setup.replace(
                    f"~/.{client.lower()}/config.toml", "config.toml", 1
                )
                text = before + setup + after
            yield relative, text


def test_version_agrees_in_package_project_lock_and_server() -> None:
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    project_version = re.search(r'(?m)^version = "([^"]+)"$', project)
    lock_version = re.search(r'(?m)^name = "cloudtalk-mcp"\nversion = "([^"]+)"$', lock)
    assert project_version and lock_version
    declared, locked = project_version[1], lock_version[1]

    assert declared == locked == cloudtalk_mcp.__version__ == server.mcp.version
    assert re.fullmatch(r"0\.3\.0", declared)
    assert f"## {declared}" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_registry_manifest_matches_local_package_and_credentials() -> None:
    manifest = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    (package,) = manifest["packages"]
    assert manifest["version"] == package["version"] == server.mcp.version
    assert manifest["name"] == "io.github.rosenadvertising/cloudtalk-mcp"
    assert manifest["repository"] == {
        "source": "github",
        "url": "https://github.com/RosenAdvertising/cloudtalk-mcp",
    }
    assert package["registryType"] == "pypi"
    assert package["identifier"] == "cloudtalk-mcp"
    assert package["transport"] == {"type": "stdio"}
    credentials = package["environmentVariables"]
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert [item["name"] for item in credentials] == re.findall(r"(?m)^(\w+)=", example)
    for item in credentials:
        assert item["isRequired"] is True and item["isSecret"] is True
        assert not ({"value", "default"} & item.keys())


def test_shared_contract_body_matches_its_pinned_hash() -> None:
    header, marker, body = (ROOT / CONTRACT_FILE).read_bytes().partition(MARKER)

    assert marker and body.startswith(b"DIGESTS =")
    assert sha256(body).hexdigest() == SHARED_BODY_SHA256
    assert b'"package": "cloudtalk_mcp", "vendor": "cloudtalk",' in header
    assert contract.CONTRACT["UNAVAILABLE"] == set(server.UNAVAILABLE) == set()


def test_formatters_are_kept_away_from_the_pinned_contract() -> None:
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "force-exclude = true" in project
    assert f'extend-exclude = ["{CONTRACT_FILE}"]' in project


def test_repository_text_has_no_overclaims_or_internal_identifiers() -> None:
    checked = []
    # Any web address passes here. Served text is held to the stricter rule
    # by the shared contract test.
    with patch.dict(contract.CONTRACT, docs=("https:/", "http:/")):
        for name, text in repository_text_files():
            contract.hygiene(text, name)
            checked.append(name)

    assert {"README.md", "CHANGELOG.md", "pyproject.toml"} <= set(checked)
    assert "cloudtalk_mcp/server.py" in checked and "tests/conftest.py" in checked
    assert ".github/workflows/ci.yml" in checked
    assert {CONTRACT_FILE, ".env.example", "uv.lock"} <= set(checked)
    assert {"server.json", "SECURITY.md"} <= set(checked)
    assert ".git" not in checked
