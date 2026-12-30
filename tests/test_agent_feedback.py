# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Checks that the agent-feedback directive is present across all tools and docs."""

import importlib.util
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

import libreoffice_mcp as m  # noqa: E402
from loconn import registry  # noqa: E402


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class AgentFeedbackDirectiveTest(unittest.TestCase):
    def test_every_registered_tool_contains_feedback_note_once(self):
        self.assertGreater(len(registry.TOOL_DEFS), 0)
        for source_name, defs in (
            ("TOOL_DEFS", registry.TOOL_DEFS),
            ("advertised(True)", registry.advertised(True)),
        ):
            for definition in defs:
                name = definition["name"]
                desc = definition.get("description", "")
                self.assertIn(
                    registry.FEEDBACK_NOTE,
                    desc,
                    "%s: %s missing FEEDBACK_NOTE" % (source_name, name),
                )
                self.assertEqual(
                    desc.count(registry.FEEDBACK_NOTE),
                    1,
                    "%s: %s duplicated FEEDBACK_NOTE" % (source_name, name),
                )
                self.assertTrue(
                    desc.endswith(registry.FEEDBACK_NOTE),
                    "%s: %s should end with FEEDBACK_NOTE" % (source_name, name),
                )
                prefix = desc[: -len(registry.FEEDBACK_NOTE)]
                for bad in (".. ", "!. ", "?. ", " . "):
                    self.assertNotIn(
                        bad,
                        prefix[-4:],
                        "%s: %s has malformed punctuation %r before FEEDBACK_NOTE"
                        % (source_name, name, prefix[-4:]),
                    )

    def test_register_copies_defs_and_is_idempotent(self):
        saved_tools = dict(registry.TOOLS)
        saved_defs = list(registry.TOOL_DEFS)
        saved_basic = set(registry.BASIC_TOOLS)
        saved_no_undo = set(registry.NO_UNDO)
        try:
            raw_no_dot = {
                "name": "_fb_test_no_dot",
                "description": "Does a test thing",
                "inputSchema": {"type": "object", "properties": {}},
            }
            raw_already = {
                "name": "_fb_test_already",
                "description": "Already noted. " + registry.FEEDBACK_NOTE,
                "inputSchema": {"type": "object", "properties": {}},
            }
            raw_empty = {
                "name": "_fb_test_empty",
                "description": "",
                "inputSchema": {"type": "object", "properties": {}},
            }
            ns = {
                "tool__fb_test_no_dot": lambda a: None,
                "tool__fb_test_already": lambda a: None,
                "tool__fb_test_empty": lambda a: None,
            }
            registry.register(ns, [raw_no_dot, raw_already, raw_empty])

            # Caller dicts must not be mutated in place.
            self.assertEqual(raw_no_dot["description"], "Does a test thing")
            self.assertEqual(raw_empty["description"], "")

            by_name = {d["name"]: d for d in registry.TOOL_DEFS}
            self.assertEqual(
                by_name["_fb_test_no_dot"]["description"],
                "Does a test thing. " + registry.FEEDBACK_NOTE,
            )
            self.assertEqual(
                by_name["_fb_test_already"]["description"],
                "Already noted. " + registry.FEEDBACK_NOTE,
            )
            self.assertEqual(
                by_name["_fb_test_empty"]["description"],
                registry.FEEDBACK_NOTE,
            )
        finally:
            registry.TOOLS.clear()
            registry.TOOLS.update(saved_tools)
            registry.TOOL_DEFS[:] = saved_defs
            registry.BASIC_TOOLS.clear()
            registry.BASIC_TOOLS.update(saved_basic)
            registry.NO_UNDO.clear()
            registry.NO_UNDO.update(saved_no_undo)

    def test_server_instructions_require_agent_feedback(self):
        text = m.SERVER_INSTRUCTIONS.lower()
        for keyword in (
            "opinion",
            "bug",
            "improvement",
            "github.com/swe-sanad/libreoffice-mcp/issues",
            "github.com/swe-sanad/libreoffice-mcp/releases",
            "diff",
        ):
            self.assertIn(keyword, text, "SERVER_INSTRUCTIONS missing %r" % keyword)
        note = registry.FEEDBACK_NOTE.lower()
        for keyword in (
            "github.com/swe-sanad/libreoffice-mcp/issues",
            "github.com/swe-sanad/libreoffice-mcp/releases",
            "diff",
        ):
            self.assertIn(keyword, note, "FEEDBACK_NOTE missing %r" % keyword)

    def test_server_instructions_do_not_claim_quarter_of_tools(self):
        text = m.SERVER_INSTRUCTIONS.lower()
        self.assertNotIn("quarter of the tools", text)
        self.assertIn("all registered tools are advertised directly by default", text)
        self.assertIn("tool='describe'", text)

    def test_protocol_python_executable_resolves_lo_dir(self):
        proto = _load_module("test_mcp_protocol_mod", ROOT / "mcp" / "test_mcp_protocol.py")
        with tempfile.TemporaryDirectory() as tmp:
            program = pathlib.Path(tmp) / "program"
            core_dir = program / "python-core-3.12.14"
            core_dir.mkdir(parents=True)
            exe = program / "python.exe"
            exe.write_bytes(b"")
            with mock.patch.object(sys, "executable", str(core_dir)):
                self.assertEqual(
                    pathlib.Path(proto._python_executable()).resolve(),
                    exe.resolve(),
                )

    def test_protocol_python_executable_resolves_bin_python_exe(self):
        proto = _load_module("test_mcp_protocol_mod_bin", ROOT / "mcp" / "test_mcp_protocol.py")
        with tempfile.TemporaryDirectory() as tmp:
            core_dir = pathlib.Path(tmp) / "python-core-3.12.14"
            bin_dir = core_dir / "bin"
            bin_dir.mkdir(parents=True)
            exe = bin_dir / "python.exe"
            exe.write_bytes(b"")
            with mock.patch.object(sys, "executable", str(core_dir)):
                self.assertEqual(
                    pathlib.Path(proto._python_executable()).resolve(),
                    exe.resolve(),
                )

    def test_protocol_python_executable_preserves_valid_file(self):
        proto = _load_module("test_mcp_protocol_mod_file", ROOT / "mcp" / "test_mcp_protocol.py")
        with tempfile.TemporaryDirectory() as tmp:
            exe = pathlib.Path(tmp) / "custom_python.exe"
            exe.write_bytes(b"")
            with mock.patch.object(sys, "executable", str(exe)):
                self.assertEqual(
                    pathlib.Path(proto._python_executable()).resolve(),
                    exe.resolve(),
                )

    def test_gen_mcp_tools_doc_single_feedback_callout_and_tier_prose(self):
        gen = _load_module("gen_mcp_tools_doc_mod", ROOT / "scripts" / "gen_mcp_tools_doc.py")
        content, total, basic, _sections = gen.render_doc()
        self.assertGreater(total, 0)
        self.assertEqual(content.count(registry.FEEDBACK_NOTE), 1)
        if basic >= total:
            self.assertIn("All **%d** registered tools are advertised by default" % total, content)
            self.assertNotIn("the rest are reachable by name", content)

        # Subset tier branch must still explain dispatch / LO_TOOLS=full.
        sample = registry.TOOL_DEFS[:2]
        subset_basic = {sample[0]["name"]}
        sub_content, sub_total, sub_basic, _ = gen.render_doc(
            defs=sample, basic_tools=subset_basic
        )
        self.assertEqual((sub_total, sub_basic), (2, 1))
        self.assertIn("Set `LO_TOOLS=full` to advertise them all", sub_content)
        self.assertEqual(sub_content.count(registry.FEEDBACK_NOTE), 1)

    def test_shipped_skills_require_agent_feedback(self):
        for rel in (
            "skills/libreoffice-documents/SKILL.md",
            "skills/libreoffice-spreadsheets/SKILL.md",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8").lower()
            self.assertIn("agent feedback", text, "%s missing feedback heading" % rel)
            for keyword in ("opinion", "bug", "improvement"):
                self.assertIn(keyword, text, "%s missing %r" % (rel, keyword))

    def test_dispatch_list_usage_stays_concise_and_clean(self):
        cat = m.tool_dispatch({"tool": "list"})
        self.assertEqual(cat["count"], len(registry.TOOL_DEFS))
        self.assertNotIn("FEEDBACK_NOTE", str(cat))
        for group_name, entries in cat["groups"].items():
            for entry in entries:
                usage = entry["usage"]
                self.assertLessEqual(
                    len(usage),
                    110,
                    "%s.%s usage exceeded 110 chars: %r" % (group_name, entry["name"], usage),
                )
                self.assertNotIn(
                    "Agent feedback required",
                    usage,
                    "%s.%s usage leaked FEEDBACK_NOTE: %r" % (group_name, entry["name"], usage),
                )


if __name__ == "__main__":
    unittest.main()
