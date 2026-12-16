"""What discovery tells a client: hints, schemas, instructions and references."""

from __future__ import annotations

import asyncio
import json
import re

import pytest
from mcp import Client
from mcp.types import InputRequiredResult

from cloudtalk_mcp import __version__, server
from cloudtalk_mcp.errors import ERROR_CODES, REQUEST_TIMEOUT_SECONDS

HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")
READ = (True, False, True, True)
EXPECTED_HINTS = {
    "who_am_i": READ,
    "list_agents": READ,
    "list_calls": READ,
    "get_call": READ,
    "list_contacts": READ,
    "get_contact": READ,
    "list_numbers": READ,
    "get_call_statistics": READ,
    "create_contact": (False, False, False, True),
    "update_contact": (False, True, True, True),
    "delete_contact": (False, True, False, True),
    "initiate_call": (False, True, False, True),
}
REFERENCES = (
    "cloudtalk://capabilities",
    "cloudtalk://guide/workflows",
    "cloudtalk://reference/safety",
)


def tools() -> dict:
    return {tool.name: tool for tool in asyncio.run(server.mcp.list_tools())}


def read(uri: str) -> str:
    result = asyncio.run(server.mcp.read_resource(uri))
    assert not isinstance(result, InputRequiredResult)
    content = next(iter(result)).content
    assert isinstance(content, str)
    return content


def test_every_tool_sets_the_four_standard_hints_explicitly() -> None:
    registered = tools()
    assert registered.keys() == EXPECTED_HINTS.keys()
    for name, tool in registered.items():
        explicit = tool.annotations.model_dump(by_alias=True, exclude_unset=True)
        assert set(HINTS) <= explicit.keys(), name
        assert all(type(explicit[hint]) is bool for hint in HINTS), name
        assert tuple(explicit[hint] for hint in HINTS) == EXPECTED_HINTS[name], name


def test_split_is_eight_reads_three_writes_and_one_delete() -> None:
    counts = json.loads(read("cloudtalk://capabilities"))["counts"]
    assert counts == {"R": 8, "W": 3, "D": 1, "U": 0, "prompts": 3, "resources": 6}


def test_no_tool_takes_a_confirmation_parameter() -> None:
    for name, tool in tools().items():
        properties = tool.input_schema.get("properties", {})
        assert not [key for key in properties if "confirm" in key.lower()], name


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        (
            "create_contact",
            {"first_name": "Example"},
            ("PUT", "/contacts/add", {"name": "Example"}),
        ),
        (
            "update_contact",
            {"contact_id": 501, "email": "caller@example.com"},
            (
                "POST",
                "/contacts/edit/501",
                {"ContactEmail": [{"email": "caller@example.com"}]},
            ),
        ),
        (
            "delete_contact",
            {"contact_id": 501},
            ("DELETE", "/contacts/delete/501", None),
        ),
        (
            "initiate_call",
            {"agent_id": 100, "to_number": "+12025550123"},
            (
                "POST",
                "/calls/create",
                {"agent_id": 100, "callee_number": "+12025550123"},
            ),
        ),
    ],
)
async def test_each_mutating_tool_reaches_the_mock_once(
    vendor, name, arguments, expected
) -> None:
    async with Client(server.mcp, cache=None) as client:
        result = await client.call_tool(name, arguments)
    assert not result.is_error, result.content
    assert vendor.mutations == [expected]


def test_tool_signatures_are_unchanged() -> None:
    signatures = {
        name: (
            list(tool.input_schema.get("properties", {})),
            tool.input_schema.get("required", []),
        )
        for name, tool in tools().items()
    }
    paging = ["page", "limit"]
    contact = ["first_name", "last_name", "phone", "email"]
    assert signatures == {
        "who_am_i": ([], []),
        "list_agents": (paging, []),
        "list_calls": ([*paging, "date_from", "date_to", "status"], []),
        "get_call": (["call_id"], ["call_id"]),
        "initiate_call": (["agent_id", "to_number"], ["agent_id", "to_number"]),
        "list_contacts": ([*paging, "query"], []),
        "get_contact": (["contact_id"], ["contact_id"]),
        "create_contact": (contact, ["first_name"]),
        "update_contact": (["contact_id", *contact], ["contact_id"]),
        "delete_contact": (["contact_id"], ["contact_id"]),
        "list_numbers": (paging, []),
        "get_call_statistics": ([], []),
    }


def test_every_tool_and_parameter_is_titled_and_described() -> None:
    for name, tool in tools().items():
        assert tool.title, name
        description = tool.description.strip()
        assert 0 < len(description) <= 1024, name
        first_sentence = re.split(r"(?<=\.)\s", description, maxsplit=1)[0]
        assert len(first_sentence) <= 120, (name, first_sentence)
        for parameter, schema in tool.input_schema.get("properties", {}).items():
            assert schema.get("description"), (name, parameter)


def test_list_tools_share_one_bounded_paging_contract() -> None:
    for name, tool in tools().items():
        paging = server.TOOL_METADATA[name]["pagination"]
        if not name.startswith("list_"):
            assert paging is None, name
            continue
        properties = tool.input_schema["properties"]
        assert paging["class"] in {"PG-A", "PG-B"}, name
        assert paging["parameters"] == {
            "page": {"default": properties["page"]["default"]},
            "limit": {
                "default": properties["limit"]["default"],
                "maximum": properties["limit"]["maximum"],
            },
        }
        assert properties["limit"]["default"] == server.DEFAULT_LIMIT <= 50
        assert properties["limit"]["maximum"] == server.MAX_LIMIT <= 200
        assert str(server.MAX_LIMIT) in properties["limit"]["description"]


def test_instructions_fit_the_limits_and_use_the_code_constants() -> None:
    text = server.mcp.instructions
    assert text is not None
    lead = text.split("\n\n", 1)[0]
    assert len(text) <= 4096 and len(text.encode()) <= 4096
    assert 0 < len(lead) <= 512
    assert f"up to {server.MAX_LIMIT} records" in lead
    assert f"default {server.DEFAULT_LIMIT}, maximum {server.MAX_LIMIT}" in text
    assert f"first page is {server.FIRST_PAGE}" in text
    assert f"times out after {REQUEST_TIMEOUT_SECONDS} seconds" in text
    assert not re.search(r"read[- ]only", lead, re.I)
    cited = {name for name in tools() if re.search(rf"\b{name}\b", text)}
    assert len(cited) <= 12
    for uri in REFERENCES:
        assert uri in text


def test_capabilities_are_generated_from_the_live_registry(monkeypatch) -> None:
    before = json.loads(read("cloudtalk://capabilities"))
    registered = tools()
    assert before["name"] == "cloudtalk" and before["version"] == __version__
    assert before["tools"].keys() == registered.keys()
    assert before["unavailable"] == []
    assert before["resources"] == sorted(
        str(resource.uri) for resource in asyncio.run(server.mcp.list_resources())
    )
    assert before["prompts"] == {
        "missed_call_review": ["date_from", "date_to"],
        "call_quality_review": ["call_id"],
        "agent_performance_brief": ["date_from", "date_to"],
    }

    def list_probe_records() -> dict:
        """Synthetic read used only by this test."""
        return {}

    monkeypatch.setitem(
        server.TOOL_METADATA,
        "list_probe_records",
        {"group": "probe", "pagination": None},
    )
    server.mcp.add_tool(list_probe_records, annotations=server.READ)
    try:
        after = json.loads(read("cloudtalk://capabilities"))
    finally:
        server.mcp.remove_tool("list_probe_records")
    assert after["counts"]["R"] == before["counts"]["R"] + 1
    assert after["tools"]["list_probe_records"]["group"] == "probe"
    assert json.loads(read("cloudtalk://capabilities")) == before


def test_safety_reference_lists_every_tool_code_and_credential_name() -> None:
    safety = read("cloudtalk://reference/safety")
    for name in tools():
        assert f"`{name}`" in safety, name
    for code in ERROR_CODES:
        assert f"| {code} |" in safety, code
    for variable in ("CLOUDTALK_KEY_ID", "CLOUDTALK_KEY_SECRET"):
        assert variable in safety
    assert "- `delete_contact` · delete · false, true, false, true" in safety
    assert "## Unavailable operations\n\nNone." in safety


def test_earlier_safety_address_returns_the_same_text() -> None:
    assert read("cloudtalk://security-notes") == read("cloudtalk://reference/safety")


def test_reference_resources_contact_nothing(vendor) -> None:
    for uri in (*REFERENCES, "cloudtalk://security-notes"):
        assert read(uri).strip()
    assert vendor.requests == []


@pytest.mark.parametrize("uri", ["cloudtalk://numbers", "cloudtalk://agents"])
def test_live_resources_state_their_cap_and_read_one_page(vendor, uri: str) -> None:
    resource = next(
        item
        for item in asyncio.run(server.mcp.list_resources())
        if str(item.uri) == uri
    )
    assert resource.description is not None
    assert f"up to {server.RESOURCE_LIMIT}" in resource.description
    assert not re.match(r"\s*all\b", resource.description, re.I)

    body = json.loads(read(uri))

    assert body["meta"]["requested_limit"] == server.RESOURCE_LIMIT
    assert len(vendor.requests) == 1 and vendor.requests[0][0] == "GET"
    assert vendor.mutations == []


def test_guide_maps_each_prompt_to_a_recipe() -> None:
    guide = read("cloudtalk://guide/workflows")
    for prompt in asyncio.run(server.mcp.list_prompts()):
        assert f"(prompt `{prompt.name}`)" in guide
