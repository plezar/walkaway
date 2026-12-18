"""Check the plugin layout as an Agent host reads it from the repository."""

import json
import re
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


def test_skills_do_not_name_an_agent_host(codex_plugin):
    _, skills = codex_plugin
    for name in SKILL_LINKS:
        path = skills / name / "SKILL.md"
        # Link targets are file paths, not guidance.
        prose = re.sub(r"\]\([^)]*\)", "]", path.read_text())
        assert not re.search(r"codex|claude", prose, re.IGNORECASE), path
