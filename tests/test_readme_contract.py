"""The README is checked against the live registry and the synthetic account."""

from __future__ import annotations

import ast
import asyncio
import json
import re
from pathlib import Path

from mcp import Client
from mcp.types import TextContent

from cloudtalk_mcp import server

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
LINES = README.splitlines()
COMMAND = [
    "run",
    "--locked",
    "--directory",
    "/absolute/path/to/cloudtalk-mcp",
    "cloudtalk-mcp",
]


def section(heading: str) -> str:
    """Text from a heading to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    match = re.search(
        rf"(?ms)^{re.escape(heading)}\n(.*?)(?=^#{{1,{level}}} |\Z)", README
    )
    assert match, f"missing section {heading}"
    return match[1]


def fenced(text: str, language: str) -> list[str]:
    return re.findall(rf"(?ms)^```{language}\n(.*?)^```", text)


def first_column(text: str) -> list[str]:
    rows = [line for line in text.splitlines() if line.startswith("|")][2:]
    names = []
    for row in rows:
        match = re.fullmatch(r"`([^`]+)`", row.split("|")[1].strip())
        assert match, row
        names.append(match[1])
    return names


def registry(kind: str) -> list:
    return asyncio.run(getattr(server.mcp, f"list_{kind}")())


def test_tagged_banner_is_line_one() -> None:
    banner = LINES[0]
    assert banner.startswith(
        '<p align="center"><a href="https://rosenadvertising.com/datalink/?'
    )
    assert "utm_campaign=cloudtalk-mcp" in banner
    assert 'alt="Ask about hosting' in banner
    assert 'alt="' in banner and banner.endswith("</a></p>")
    assert LINES[2] == "# CloudTalk MCP server"


def test_worked_read_and_its_result_sit_in_the_first_150_words() -> None:
    result_block = re.search(r"(?ms)^```json\n.*?^```", README)
    call_block = re.search(r"(?ms)^```text\n(.*?)^```", README)
    assert call_block and result_block
    assert call_block.start() < result_block.start()
    assert len(README[: result_block.end()].split()) <= 150


def test_worked_read_replays_against_the_synthetic_account(vendor) -> None:
    call = ast.parse(fenced(README, "text")[0].strip(), mode="eval").body
    assert isinstance(call, ast.Call) and not call.args
    assert isinstance(call.func, ast.Name)
    name = call.func.id
    assert name == "list_calls"
    arguments = {}
    for keyword in call.keywords:
        assert keyword.arg is not None and keyword.arg not in arguments
        arguments[keyword.arg] = ast.literal_eval(keyword.value)
    tool = next(tool for tool in registry("tools") if tool.name == name)
    assert tool.annotations.read_only_hint is True
    assert arguments.keys() <= tool.input_schema["properties"].keys()
    assert {"date_from", "date_to"} <= arguments.keys()

    async def replay() -> dict:
        async with Client(server.mcp, cache=None) as client:
            result = await client.call_tool(name, arguments)
            assert not result.is_error, result.content
            assert isinstance(result.content[0], TextContent)
            return json.loads(result.content[0].text)

    assert asyncio.run(replay()) == json.loads(fenced(README, "json")[0])
    assert vendor.mutations == []


def test_scope_line_matches_the_registry() -> None:
    match = re.search(
        r"\*\*(\d+) tools\*\* \((\d+) read · (\d+) write · (\d+) delete · "
        r"(\d+) unavailable\) · \*\*(\d+) prompts\*\* · \*\*(\d+) resources\*\*",
        section("## Scope and limits"),
    )
    assert match
    counts = {"R": 0, "W": 0, "D": 0}
    for tool in registry("tools"):
        counts[server._tool_class(tool)] += 1
    assert [int(value) for value in match.groups()] == [
        len(registry("tools")),
        counts["R"],
        counts["W"],
        counts["D"],
        len(server.UNAVAILABLE),
        len(registry("prompts")),
        len(registry("resources")),
    ]
    assert f"registers {len(registry('tools'))} tools" in section("## Tools")


def test_tool_prompt_and_resource_tables_equal_the_registry() -> None:
    tools = registry("tools")
    assert first_column(section("## Tools")) == [tool.name for tool in tools]
    assert first_column(section("## Prompts")) == [
        prompt.name for prompt in registry("prompts")
    ]
    assert first_column(section("## Resources")) == [
        str(resource.uri) for resource in registry("resources")
    ]
    classes = {
        row.split("|")[1].strip(" `"): row.split("|")[2].strip()
        for row in section("## Tools").splitlines()
        if row.startswith("| `")
    }
    assert classes == {tool.name: server._tool_class(tool) for tool in tools}
    for prompt in registry("prompts"):
        row = next(
            line
            for line in section("## Prompts").splitlines()
            if line.startswith(f"| `{prompt.name}`")
        )
        assert re.findall(r"`([^`]+)`", row.split("|")[2]) == [
            argument.name for argument in prompt.arguments
        ]


def test_safety_table_matches_the_registered_hints() -> None:
    rows = {
        cells[1].strip(" `"): [cell.strip() == "true" for cell in cells[2:6]]
        for cells in (
            line.split("|")
            for line in section("## Safety").splitlines()
            if line.startswith("| `") or line.startswith("| Each read tool")
        )
    }
    for tool in registry("tools"):
        hints = tool.annotations
        actual = [
            hints.read_only_hint,
            hints.destructive_hint,
            hints.idempotent_hint,
            hints.open_world_hint,
        ]
        key = "Each read tool" if hints.read_only_hint else tool.name
        assert rows[key] == actual, tool.name


def test_four_client_blocks_start_the_documented_entry_point() -> None:
    clients = section("## Connect a client")
    headings = re.findall(r"(?m)^### (.+)$", clients)
    assert len(headings) == 4
    assert headings[:3] == ["Claude Desktop", "Claude Code", "Cursor"]
    toml_client = headings[3]
    assert f"~/.{toml_client.lower()}/config.toml" in clients

    for name in ("Claude Desktop", "Cursor"):
        (block,) = fenced(section(f"### {name}"), "json")
        entry = json.loads(block)["mcpServers"]["cloudtalk"]
        assert entry == {"command": "uv", "args": COMMAND}

    (shell,) = fenced(section("### Claude Code"), "bash")
    assert shell.split() == ["claude", "mcp", "add", "cloudtalk", "--", "uv", *COMMAND]

    (toml,) = fenced(section(f"### {toml_client}"), "toml")
    assert toml.splitlines()[0] == "[mcp_servers.cloudtalk]"
    assert 'command = "uv"' in toml.splitlines()
    args = next(line for line in toml.splitlines() if line.startswith("args = "))
    assert json.loads(args.removeprefix("args = ")) == COMMAND

    scripts = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'cloudtalk-mcp = "cloudtalk_mcp.server:main"' in scripts


def test_environment_names_agree_with_the_code_and_the_example_file() -> None:
    settings = section("## Install") + section("### HTTP mode")
    documented = set(re.findall(r"(?m)^\| `([A-Z][A-Z0-9_]+)`", settings))
    in_code = set()
    for path in (ROOT / "cloudtalk_mcp").rglob("*.py"):
        in_code.update(
            re.findall(r"\bCLOUDTALK_[A-Z0-9_]+\b", path.read_text(encoding="utf-8"))
        )
    example = set(
        re.findall(r"(?m)^([A-Z][A-Z0-9_]+)=", (ROOT / ".env.example").read_text())
    )
    assert in_code | {"PORT"} == documented
    assert example == {"CLOUDTALK_KEY_ID", "CLOUDTALK_KEY_SECRET"} <= documented


def test_write_delete_and_http_exposure_are_disclosed() -> None:
    scope = section("## Scope and limits")
    assert "creates and updates contacts, deletes contacts for good" in scope
    assert "places outbound calls on live phone lines" in scope
    warning = next(line for line in LINES if line.startswith("> **Security:"))
    assert "including write and delete tools" in warning
    assert "no authentication and no TLS" in warning
    assert not re.search(r"\bread[- ]only (?:MCP )?server\b", README, re.I)


def test_relative_links_and_anchors_resolve() -> None:
    anchors = {
        re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")
        for heading in re.findall(r"(?m)^#{1,6} (.+)$", README)
    }
    for target in re.findall(r"\]\(([^)\s]+)\)", README):
        if target.startswith("#"):
            assert target[1:] in anchors, target
        elif not target.startswith(("http://", "https://")):
            assert (ROOT / target).is_file(), target


def test_footer_is_the_last_two_lines() -> None:
    assert README.endswith("\n") and not README.endswith("\n\n")
    firm, hosting = LINES[-2:]
    assert firm == (
        "Built and maintained by [Rosen Advertising](https://rosenadvertising.com/)."
    )
    assert re.fullmatch(
        r"Ask about hosting with \[DataLink\]\(https://rosenadvertising\.com/datalink/"
        r"\?[^)]*utm_campaign=cloudtalk-mcp\)\.",
        hosting,
    )
    assert LINES[-3] == ""
