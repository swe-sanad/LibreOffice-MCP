# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Offline guards keeping docs, manifests, and generated references in sync."""

import importlib.util
import json
import pathlib
import re
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

import libreoffice_mcp as m  # noqa: E402
from loconn import registry  # noqa: E402


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DocsAndManifestSyncTest(unittest.TestCase):
    def test_all_stamped_versions_match_server_version(self):
        version = m.SERVER_VERSION

        mcpb = json.loads((ROOT / "mcpb" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(mcpb["version"], version)

        agy = json.loads(
            (ROOT / ".antigravity-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(agy["version"], version)

        claude = json.loads(
            (ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(claude["version"], version)

        market = json.loads(
            (ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
        )
        self.assertEqual(market["metadata"]["version"], version)

        ext_xml = ET.fromstring((ROOT / "ext" / "description.xml").read_text(encoding="utf-8"))
        ver_el = ext_xml.find("{http://openoffice.org/extensions/description/2006}version")
        self.assertIsNotNone(ver_el)
        self.assertEqual(ver_el.attrib.get("value"), version)

    def test_mcp_tools_doc_matches_live_registry(self):
        gen = _load_module("gen_mcp_tools_doc_sync", ROOT / "scripts" / "gen_mcp_tools_doc.py")
        expected, _total, _basic, _sections = gen.render_doc()
        actual = (ROOT / "docs" / "MCP-TOOLS.md").read_text(encoding="utf-8")
        self.assertEqual(
            actual,
            expected,
            "docs/MCP-TOOLS.md is stale — run `python scripts/gen_mcp_tools_doc.py`",
        )

    def test_changelog_has_current_version_heading(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(
            "## [%s]" % m.SERVER_VERSION,
            changelog,
            "CHANGELOG.md is missing an entry for current SERVER_VERSION %s" % m.SERVER_VERSION,
        )

    def test_active_manifests_and_docs_use_canonical_repo_url(self):
        active_files = (
            "README.md",
            "CLAUDE.md",
            "CONTRIBUTING.md",
            "mcp/README.md",
            ".antigravity-plugin/README.md",
            ".antigravity-plugin/plugin.json",
            ".claude-plugin/plugin.json",
            ".claude-plugin/marketplace.json",
            "mcpb/manifest.json",
            "ext/description.xml",
            "docs/PRIVACY.md",
            "docs/SECURITY.md",
            "docs/CROSS-AGENT.md",
            "docs/BUILDING.md",
            "docs/ANTHROPIC-SUBMISSION.md",
            "docs/ANTIGRAVITY-SUBMISSION.md",
            "docs/TEST-PLAN.md",
        )
        old_url_re = re.compile(
            r"github\.com/(?:swe-sanad|SWE-Pioneers)/LibreOffice-Claude-Connector",
            re.IGNORECASE,
        )
        for rel in active_files:
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIsNone(
                old_url_re.search(text),
                "%s still references the old LibreOffice-Claude-Connector GitHub URL" % rel,
            )

    def test_manifests_and_top_docs_match_registered_tool_count(self):
        count = len(registry.TOOLS)
        expected_str = str(count)
        for rel in (
            "README.md",
            "CLAUDE.md",
            "CONTRIBUTING.md",
            "mcp/README.md",
            ".antigravity-plugin/README.md",
            ".antigravity-plugin/plugin.json",
            ".claude-plugin/plugin.json",
            ".claude-plugin/marketplace.json",
            "mcpb/manifest.json",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn(
                expected_str,
                text,
                "%s does not mention the current registered tool count (%d)" % (rel, count),
            )


if __name__ == "__main__":
    unittest.main()
