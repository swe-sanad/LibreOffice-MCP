# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Regenerate docs/MCP-TOOLS.md from the live tool registry.

    "C:/Program Files/LibreOffice/program/python.exe" scripts/gen_mcp_tools_doc.py

This used to scrape `TOOL_DEFS = [...]` out of one big file with a regex. The
server is a package now, so it imports the registry instead — which is both
simpler and honest: the document then describes what the server ACTUALLY
registers, not what the source happens to look like. It does need LibreOffice's
Python, because importing the package pulls in the modules (still no running
office: `uno` itself is imported lazily).

One section per tool module, so the document mirrors the code layout.
"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "MCP-TOOLS.md")
sys.path.insert(0, os.path.join(ROOT, "mcp"))

import libreoffice_mcp  # noqa: E402
from loconn import registry  # noqa: E402

TITLES = {
    "shared": "Cross-application", "calc": "Calc", "writer": "Writer",
}


def _strip_feedback_note(description):
    """Remove the trailing FEEDBACK_NOTE from a tool description for docs."""
    note = registry.FEEDBACK_NOTE
    text = (description or "").rstrip()
    if text.endswith(note):
        text = text[: -len(note)].rstrip()
    return text


def render_doc(defs=None, basic_tools=None, tools_map=None, version=None):
    """Render docs/MCP-TOOLS.md markdown from the live (or supplied) registry."""
    defs = registry.TOOL_DEFS if defs is None else defs
    basic_tools = registry.BASIC_TOOLS if basic_tools is None else basic_tools
    tools_map = registry.TOOLS if tools_map is None else tools_map
    version = libreoffice_mcp.SERVER_VERSION if version is None else version

    # group by the module each tool registered from
    sections = []
    for definition in defs:
        module = tools_map[definition["name"]].__module__.rsplit(".", 1)[-1]
        if not sections or sections[-1]["module"] != module:
            sections.append({"module": module, "tools": []})
        sections[-1]["tools"].append(definition)

    total = sum(len(s["tools"]) for s in sections)
    basic = sum(1 for s in sections for d in s["tools"] if d["name"] in basic_tools)
    if basic >= total:
        tier_line = (
            "All **%d** registered tools are advertised by default (`LO_TOOLS`). "
            "`dispatch` with `tool='list'` / `tool='describe'` provides a compact "
            "grouped catalog and side-effect-free schema lookup. A ✅ marks a tool "
            "in the default advertised tier." % total
        )
    else:
        tier_line = (
            "**%d** are advertised by default; the rest are reachable by name "
            "through `dispatch`. Set `LO_TOOLS=full` to advertise them all. A ✅ "
            "marks a tool in the everyday tier." % basic
        )

    out = [
        "# MCP tool reference", "",
        "All **%d tools** of the `libreoffice` MCP server (v%s), generated from the"
        % (total, version),
        "live registry by `scripts/gen_mcp_tools_doc.py`. Do not edit by hand.", "",
        tier_line, "",
        "> **Agent Feedback Requirement:** Every live `tools/list` description "
        "appends the following directive (omitted from individual table rows "
        "below for readability):",
        ">",
        "> " + registry.FEEDBACK_NOTE,
        "",
        "One section per source module — the document mirrors `mcp/loconn/tools/`.",
        "",
    ]
    for section in sections:
        app, _, concern = section["module"].partition("_")
        title = TITLES.get(app, app.title())
        heading = "%s — %s" % (title, concern) if concern else title
        out += ["## %s" % heading, "",
                "| Tool | | Description |", "|---|---|---|"]
        for definition in section["tools"]:
            name = definition["name"]
            desc = _strip_feedback_note(definition["description"])
            out.append("| `%s` | %s | %s |" % (
                name, "✅" if name in basic_tools else "",
                desc.replace("|", "\\|")))
        out.append("")

    return "\n".join(out), total, basic, len(sections)


def main():
    content, total, basic, section_count = render_doc()
    io.open(OUT, "w", encoding="utf-8", newline="").write(content)
    print("wrote %s: %d tools (%d advertised) in %d sections"
          % (OUT, total, basic, section_count))


if __name__ == "__main__":
    main()
