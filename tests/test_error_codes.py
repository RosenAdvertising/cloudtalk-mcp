"""Every expected failure reads ``CODE: what happened. What to do next.``"""

from __future__ import annotations

import asyncio
import inspect
import logging
import re
from typing import Any

import pytest
import requests
from conftest import FakeResponse
from mcp import Client
from mcp.types import TextContent

from cloudtalk_mcp import errors, server

SHAPE = re.compile(r"(?P<code>[A-Z_]+): [^:\n]+\. [^\n]+[.!]")
MARKER = "synthetic-marker-private@example.com"


async def _call(name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
    async with Client(server.mcp, cache=None) as client:
        result = await client.call_tool(name, arguments)
        assert isinstance(result.content[0], TextContent)
        return result.is_error, result.content[0].text


def call(name: str, arguments: dict[str, Any] | None = None) -> str:
    is_error, text = asyncio.run(_call(name, arguments or {}))
    assert is_error, text
    return text


def code_of(text: str) -> str:
    match = SHAPE.fullmatch(text)
    assert match, text
    assert match["code"] in errors.ERROR_CODES
    return match["code"]


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (400, "VALIDATION_ERROR"),
        (401, "AUTH_FAILED"),
        (403, "PERMISSION_DENIED"),
        (404, "NOT_FOUND"),
        (405, "UNSUPPORTED"),
        (409, "UPSTREAM_ERROR"),
        (422, "VALIDATION_ERROR"),
        (429, "RATE_LIMITED"),
        (500, "UPSTREAM_ERROR"),
        (501, "UNSUPPORTED"),
        (503, "UPSTREAM_ERROR"),
    ],
)
def test_vendor_status_maps_to_one_code_without_leaking_the_body(
    vendor, caplog, status: int, code: str
) -> None:
    vendor.failure = FakeResponse(
        status, {"message": MARKER, "error": MARKER}, {"X-Debug": MARKER}
    )
    with caplog.at_level(logging.DEBUG):
        text = call("list_agents")

    assert code_of(text) == code
    assert MARKER not in text + caplog.text
    assert not re.search(r"https?://|authorization\s*:|traceback", caplog.text, re.I)


@pytest.mark.parametrize(
    ("tool", "arguments", "write"),
    [
        ("list_calls", {}, False),
        ("create_contact", {"first_name": "Example"}, True),
        ("delete_contact", {"contact_id": 501}, True),
        ("initiate_call", {"agent_id": 100, "to_number": "+12025550123"}, True),
    ],
)
def test_timeout_has_its_own_code_and_flags_an_unknown_write_outcome(
    vendor, tool: str, arguments: dict[str, Any], write: bool
) -> None:
    vendor.failure = requests.Timeout(MARKER)

    text = call(tool, arguments)

    assert code_of(text) == "TIMEOUT"
    assert f"within {errors.REQUEST_TIMEOUT_SECONDS} seconds" in text
    assert ("outcome is unknown" in text) is write
    assert MARKER not in text


@pytest.mark.parametrize(
    "body", [[], {"message": MARKER}, {"responseData": {"data": MARKER}}]
)
def test_malformed_list_data_cannot_look_like_a_complete_page(vendor, body) -> None:
    vendor.failure = FakeResponse(200, body)
    message = call("list_calls", {"date_from": "2026-01-05", "date_to": "2026-01-06"})
    assert code_of(message) == "UPSTREAM_ERROR"
    assert MARKER not in message


def test_connection_failure_is_an_upstream_error(vendor) -> None:
    vendor.failure = requests.ConnectionError(MARKER)

    read, write = (
        call("who_am_i"),
        call("update_contact", {"contact_id": 501, "phone": "+12025550123"}),
    )

    assert code_of(read) == code_of(write) == "UPSTREAM_ERROR"
    assert "connection failed" in read
    assert "outcome is unknown" in write and "outcome is unknown" not in read


@pytest.mark.parametrize(
    ("tool", "arguments", "lookup"),
    [
        ("get_call", {"call_id": 404}, "list_calls"),
        ("get_contact", {"contact_id": 404}, "list_contacts"),
        (
            "update_contact",
            {"contact_id": 404, "email": "a@example.com"},
            "list_contacts",
        ),
        ("delete_contact", {"contact_id": 404}, "list_contacts"),
        (
            "initiate_call",
            {"agent_id": 404, "to_number": "+12025550123"},
            "list_agents",
        ),
    ],
)
def test_not_found_names_the_tool_that_lists_valid_ids(
    vendor, tool: str, arguments: dict[str, Any], lookup: str
) -> None:
    vendor.failure = FakeResponse(404, {"message": MARKER})

    text = call(tool, arguments)

    assert code_of(text) == "NOT_FOUND"
    assert f"Look up a current ID with {lookup}," in text


def test_rate_limit_says_no_retry_happened_and_how_long_to_wait(vendor) -> None:
    vendor.failure = FakeResponse(429, {"message": MARKER}, {"Retry-After": "7"})

    text = call("list_numbers")

    assert text == (
        "RATE_LIMITED: CloudTalk rate limit reached and the server did not retry. "
        "Retry after 7 seconds."
    )
    assert len(vendor.requests) == 1


def test_invalid_argument_names_the_parameter_before_any_request(vendor) -> None:
    schema_error = call("list_calls", {"limit": 101})
    path_error = asyncio.run(_call("get_contact", {"contact_id": "../501"}))[1]

    assert schema_error == (
        "VALIDATION_ERROR: Invalid arguments for list_calls. "
        "'limit' must be an integer from 1 to 100."
    )
    assert code_of(path_error) == "VALIDATION_ERROR" and "contact_id" in path_error
    assert vendor.requests == []


def test_failed_write_records_no_mutation(vendor) -> None:
    vendor.failure = FakeResponse(403, {"message": MARKER})

    assert code_of(call("delete_contact", {"contact_id": 501})) == "PERMISSION_DENIED"
    assert vendor.mutations == []


def test_resource_read_keeps_a_known_failure_code(vendor) -> None:
    vendor.failure = FakeResponse(401, {"message": MARKER})

    with pytest.raises(Exception) as raised:
        asyncio.run(server.mcp.read_resource("cloudtalk://agents"))

    assert code_of(str(raised.value)) == "AUTH_FAILED"
    assert MARKER not in str(raised.value)


def test_every_error_class_uses_the_shape_and_a_listed_code() -> None:
    samples = {
        "NotFoundError": ("list_contacts",),
        "InvalidArgumentError": ("contact_id", "a numeric contact ID"),
        "RejectedRequestError": (400, "invalid request"),
        "RateLimitError": ("Retry after 10 seconds.",),
        "UpstreamHTTPError": (500, "upstream service error"),
        "UnsupportedOperationError": (501,),
    }
    seen = set()
    for name, cls in inspect.getmembers(errors, inspect.isclass):
        if (
            not issubclass(cls, errors.CloudTalkToolError)
            or cls is errors.CloudTalkToolError
        ):
            continue
        if cls is errors.TransportError:
            built = [
                cls(write=w, timeout=t) for w in (False, True) for t in (False, True)
            ]
        else:
            built = [cls(*samples.get(name, ()))]
        for error in built:
            seen.add(code_of(str(error)))
            assert error.code == code_of(str(error))
    assert seen == set(errors.ERROR_CODES)
