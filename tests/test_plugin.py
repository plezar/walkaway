"""Check the plugin layout as an agent host reads it from the repository."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("walkaway", "rendezvous-policy")


@pytest.fixture
def codex_plugin():
    marketplace = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
    (entry,) = marketplace["plugins"]
    plugin = (ROOT / entry["source"]["path"]).resolve()
    manifest = json.loads((plugin / ".codex-plugin/plugin.json").read_text())
    return plugin, manifest


def skill_files(plugin, manifest):
    skills = (plugin / manifest["skills"]).resolve()
    return {name: skills / name / "SKILL.md" for name in SKILLS}, skills


def test_codex_plugin_resolves_skills_from_root_folder(codex_plugin):
    plugin, manifest = codex_plugin
    files, skills = skill_files(plugin, manifest)
    # Claude plugins share this folder and cannot reach outside their root.
    assert skills == plugin / "skills"
    for name, path in files.items():
        assert re.search(rf"^name: {name}$", path.read_text(), re.MULTILINE)


def test_skill_references_resolve_within_plugin(codex_plugin):
    plugin, manifest = codex_plugin
    files, _ = skill_files(plugin, manifest)
    for path in files.values():
        text = path.read_text()
        targets = re.findall(r"\]\((\.[^)]+)\)", text)
        targets += re.findall(r"`sh (\.[^`]+)`", text)
        assert targets or path.parent.name == "rendezvous-policy"
        for target in targets:
            resolved = (path.parent / target).resolve()
            assert resolved.is_file(), (path, target)
            assert resolved.is_relative_to(plugin), (path, target)


def test_skills_do_not_name_an_agent_host(codex_plugin):
    files, _ = skill_files(*codex_plugin)
    for path in files.values():
        # Link targets are file paths, not guidance.
        prose = re.sub(r"\]\([^)]*\)", "]", path.read_text())
        assert not re.search(r"codex|claude", prose, re.IGNORECASE), path
