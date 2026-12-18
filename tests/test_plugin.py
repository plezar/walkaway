"""Check the plugin layout as an Agent host reads it from the repository."""

import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# The policy skill is self-contained; the walkaway skill links to plugin files.
SKILL_LINKS = {"walkaway": True, "rendezvous-policy": False}


@pytest.fixture
def codex_plugin():
    """Return the plugin root and its skills folder, as the marketplace resolves them."""
    marketplace = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
    (entry,) = marketplace["plugins"]
    plugin = (ROOT / entry["source"]["path"]).resolve()
    manifest = json.loads((plugin / ".codex-plugin/plugin.json").read_text())
    return plugin, (plugin / manifest["skills"]).resolve()


def test_codex_plugin_resolves_skills_from_root_folder(codex_plugin):
    plugin, skills = codex_plugin
    # Claude plugins share this folder and cannot reach outside their root.
    assert skills == plugin / "skills"
    for name in SKILL_LINKS:
        text = (skills / name / "SKILL.md").read_text()
        assert re.search(rf"^name: {name}$", text, re.MULTILINE)


def test_skill_references_resolve_within_plugin(codex_plugin):
    plugin, skills = codex_plugin
    for name, links_to_plugin in SKILL_LINKS.items():
        path = skills / name / "SKILL.md"
        text = path.read_text()
        targets = re.findall(r"\]\((\.[^)]+)\)", text)
        targets += re.findall(r"`sh (\.[^`]+)`", text)
        assert bool(targets) == links_to_plugin, path
        for target in targets:
            resolved = (path.parent / target).resolve()
            assert resolved.is_file(), (path, target)
            assert resolved.is_relative_to(plugin), (path, target)


def test_policy_skill_is_host_neutral(codex_plugin):
    _, skills = codex_plugin
    for name in ("rendezvous-policy",):
        path = skills / name / "SKILL.md"
        # Link targets are file paths, not guidance.
        prose = re.sub(r"\]\([^)]*\)", "]", path.read_text())
        assert not re.search(r"codex|claude", prose, re.IGNORECASE), path


def test_claude_plugin_resolves_shared_skills_and_hook(codex_plugin):
    marketplace = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    (entry,) = marketplace["plugins"]
    plugin = (ROOT / entry["source"]).resolve()
    manifest = json.loads((plugin / ".claude-plugin/plugin.json").read_text())
    codex_manifest = json.loads((plugin / ".codex-plugin/plugin.json").read_text())
    assert manifest["name"] == entry["name"] == codex_manifest["name"]
    runtime = json.loads((plugin / ".codex-plugin/runtime.json").read_text())
    version = tomllib.loads((plugin / "pyproject.toml").read_text())["project"][
        "version"
    ]
    assert (
        manifest["version"]
        == codex_manifest["version"]
        == runtime["version"]
        == version
    )
    assert runtime["source"].endswith(f"@v{version}")
    assert runtime["compatible"] == [version]
    assert plugin / "skills" == codex_plugin[1]
    for name in SKILL_LINKS:
        assert (plugin / "skills" / name / "SKILL.md").is_file()
    configuration = json.loads((plugin / "hooks/hooks.json").read_text())
    (event,) = configuration["hooks"]["SessionStart"]
    (hook,) = event["hooks"]
    assert hook["type"] == "command"
    assert hook["command"] == 'sh "${CLAUDE_PLUGIN_ROOT}/scripts/session-start.sh"'
    assert (plugin / "scripts/session-start.sh").is_file()


def test_session_start_hook_forwards_input_from_outside_plugin(tmp_path, monkeypatch):
    command = tmp_path / "walkaway"
    command.write_text(
        '#!/bin/sh\n[ "$1" = session-start ] || exit 1\n[ "$2" = --help ] && exit 0\ncat\n'
    )
    command.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    payload = '{"session_id":"fixture","source":"resume"}'
    result = subprocess.run(
        ["sh", ROOT / "scripts/session-start.sh"],
        cwd=tmp_path,
        input=payload,
        text=True,
        capture_output=True,
        check=True,
    )
    assert result.stdout == payload


@pytest.mark.parametrize("old_runtime", [False, True])
def test_unconfigured_hook_is_silent(tmp_path, monkeypatch, old_runtime):
    monkeypatch.setenv("PATH", str(tmp_path))
    if old_runtime:
        command = tmp_path / "walkaway"
        command.write_text("#!/bin/sh\necho unknown-command >&2\nexit 2\n")
        command.chmod(0o700)
    result = subprocess.run(
        ["/bin/sh", ROOT / "scripts/session-start.sh"],
        input="{}",
        text=True,
        capture_output=True,
        check=True,
    )
    assert (result.stdout, result.stderr) == ("", "")
