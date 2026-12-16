"""Offline CloudTalk stand-in and the adapter used by the shared contract test.

Every record below is synthetic. The stand-in answers the HTTP calls that the
real client makes, so URL building, status mapping and paging run unchanged.
Nothing here opens a socket.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
import requests
from mcp import Client
from mcp.types import TextContent

from cloudtalk_mcp import server
from cloudtalk_mcp.client import CloudTalkClient

WINDOW_START = "2026-01-05"
WINDOW_END = "2026-01-07"

# Day one is small and fixed: the README worked example replays against it.
_DAY_ONE = [
    ("1001", "answered", "09:02:00", "+12025550110"),
    ("1002", "missed", "09:14:00", "+12025550143"),
    ("1003", "answered", "11:30:00", "+12025550121"),
    ("1004", "answered", "13:05:00", "+12025550167"),
    ("1005", "missed", "16:40:00", "+12025550188"),
    ("1006", "answered", "17:20:00", "+12025550110"),
]
BULK_CALLS = 230


def _call(call_id: str, day: str, clock: str, number: str) -> dict[str, Any]:
    return {
        "Cdr": {
            "id": call_id,
            "started_at": f"{day}T{clock}+00:00",
            "public_external": number,
        }
    }


def _build_calls() -> list[tuple[str, dict[str, Any]]]:
    """Return (status, record) pairs. Missed calls are spread over every page."""
    calls = [
        (status, _call(call_id, WINDOW_START, clock, number))
        for call_id, status, clock, number in _DAY_ONE
    ]
    for index in range(BULK_CALLS):
        day = "2026-01-06" if index < BULK_CALLS // 2 else WINDOW_END
        clock = f"{8 + index % 10:02d}:{index % 60:02d}:00"
        number = f"+120255501{index % 100:02d}"
        status = "missed" if index % 7 == 3 else "answered"
        calls.append((status, _call(str(2000 + index), day, clock, number)))
    return calls


class FakeResponse:
    """The parts of requests.Response that the client reads."""

    def __init__(self, status_code: int, body: Any = None, headers=None) -> None:
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}
        self.ok = 200 <= status_code < 300
        self.text = ""

    def json(self) -> Any:
        if self._body is None:
            raise ValueError("no JSON body")
        return self._body


class MockCloudTalk:
    """In-memory CloudTalk account with a request log and a mutation log."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str, dict[str, Any]]] = []
        self.mutations: list[tuple[str, str, Any]] = []
        self.failure: Any = None
        self.omit_page_count = False
        self.calls = _build_calls()
        self.agents = [
            {
                "Agent": {
                    "id": str(100 + index),
                    "firstname": "Agent",
                    "lastname": f"Example{index:03d}",
                    "email": f"agent{index:03d}@example.com",
                }
            }
            for index in range(130)
        ]
        self.contacts = [
            {"Contact": {"id": "501", "name": "Example Caller"}},
            {"Contact": {"id": "502", "name": "Sample Person"}},
        ]
        self.numbers = [
            {"CallNumber": {"id": "9001", "public_number": "+12025550100"}},
            {"CallNumber": {"id": "9002", "public_number": "+12025550199"}},
        ]

    # -- transport ---------------------------------------------------------

    def request(self, method, url, params=None, json=None, **_kwargs):
        path = url.split(".io/api", 1)[1].removesuffix(".json")
        self.requests.append((method, path, dict(params or {})))
        if self.failure is not None:
            failure = self.failure
            if isinstance(failure, BaseException):
                raise failure
            return failure
        if method != "GET":
            self.mutations.append((method, path, json))
            return FakeResponse(200, {"responseData": {"status": 200}})
        return FakeResponse(200, self._read(path, dict(params or {})))

    def _page(self, rows: list[dict[str, Any]], params: dict[str, Any]) -> dict:
        page, limit = int(params.get("page", 1)), int(params.get("limit", 25))
        start = (page - 1) * limit
        data = {
            "itemsCount": len(rows),
            "pageCount": max(1, -(-len(rows) // limit)),
            "pageNumber": page,
            "limit": limit,
            "data": rows[start : start + limit],
        }
        if self.omit_page_count:
            del data["pageCount"]
        return {"responseData": data}

    def _read(self, path: str, params: dict[str, Any]) -> dict:
        if path == "/agents/index":
            return self._page(self.agents, params)
        if path == "/numbers/index":
            return self._page(self.numbers, params)
        if path == "/contacts/index":
            keyword = str(params.get("keyword", "")).lower()
            rows = [
                row
                for row in self.contacts
                if keyword in row["Contact"]["name"].lower()
            ]
            return self._page(rows, params)
        if path == "/calls/index":
            start = params.get("date_from", "0000-00-00")
            end = params.get("date_to", "9999-99-99")
            wanted = params.get("status")
            rows = [
                row
                for status, row in self.calls
                if start <= row["Cdr"]["started_at"][:10] <= end
                and wanted in (None, status)
            ]
            return self._page(rows, params)
        if path.startswith("/contacts/show/"):
            return {"responseData": self.contacts[0]}
        if path.startswith("/calls/"):
            return {"cdr": {"id": path.rsplit("/", 1)[1], "notes": []}}
        if path == "/statistics/realtime/groups":
            return {"responseData": {"data": {"groups": []}}}
        raise AssertionError(f"unexpected synthetic path {path}")

    # -- helpers for tests -------------------------------------------------

    def missed_ids(self, start: str = WINDOW_START, end: str = WINDOW_END) -> set[str]:
        return {
            row["Cdr"]["id"]
            for status, row in self.calls
            if status == "missed" and start <= row["Cdr"]["started_at"][:10] <= end
        }

    def client(self) -> CloudTalkClient:
        """A real client whose HTTP session is this stand-in."""
        client = object.__new__(CloudTalkClient)
        client.session = self  # type: ignore[assignment]
        client.timeout = 30
        return client


@pytest.fixture
def vendor(monkeypatch) -> MockCloudTalk:
    """Route every tool and resource to the synthetic account."""
    mock = MockCloudTalk()
    monkeypatch.setattr(server, "_client", mock.client)
    return mock


def _failure(code: str, marker: str) -> Any:
    """A CloudTalk failure that carries the marker wherever a leak could start."""
    body = {"message": marker, "error": marker}
    headers = {"X-Debug": marker}
    if code == "TIMEOUT":
        return requests.Timeout(marker)
    status = {
        "AUTH_FAILED": 401,
        "PERMISSION_DENIED": 403,
        "NOT_FOUND": 404,
        "RATE_LIMITED": 429,
        "UPSTREAM_ERROR": 503,
        "UNSUPPORTED": 501,
    }[code]
    if code == "RATE_LIMITED":
        headers["Retry-After"] = "7"
    return FakeResponse(status, body, headers)


TOOL_SAMPLES = {
    "who_am_i": {},
    "list_agents": {"page": 1, "limit": 2},
    "list_calls": {
        "date_from": WINDOW_START,
        "date_to": WINDOW_END,
        "status": "missed",
        "page": 1,
        "limit": 5,
    },
    "get_call": {"call_id": 1002},
    "list_contacts": {"query": "Example", "page": 1, "limit": 5},
    "get_contact": {"contact_id": 501},
    "list_numbers": {"page": 1, "limit": 5},
    "get_call_statistics": {},
}
PROMPT_SAMPLES = {
    "missed_call_review": {"date_from": WINDOW_START, "date_to": WINDOW_END},
    "call_quality_review": {"call_id": "1002"},
    "agent_performance_brief": {"date_from": WINDOW_START, "date_to": WINDOW_END},
}


@pytest.fixture
def gold_adapter(vendor, tmp_path):
    """Factory for the shared contract test: real server, in-memory client."""

    @asynccontextmanager
    async def factory(_contract):
        async with Client(server.mcp, cache=None) as client:

            async def error_probe(code: str, marker: str) -> str:
                if code == "VALIDATION_ERROR":
                    name, arguments = "list_agents", {"limit": marker}
                elif code == "NOT_FOUND":
                    name, arguments = "get_contact", {"contact_id": 404404}
                else:
                    name, arguments = "who_am_i", {}
                vendor.failure = (
                    None if code == "VALIDATION_ERROR" else _failure(code, marker)
                )
                try:
                    result = await client.call_tool(name, arguments)
                finally:
                    vendor.failure = None
                assert result.is_error
                assert isinstance(result.content[0], TextContent)
                return result.content[0].text

            yield SimpleNamespace(
                server=server.mcp,
                client=client,
                prompt_samples=PROMPT_SAMPLES,
                tool_samples=TOOL_SAMPLES,
                mutations=vendor.mutations,
                metadata=server.TOOL_METADATA,
                stdio="cloudtalk_mcp.server:main",
                stdio_env={
                    "CLOUDTALK_KEY_ID": "synthetic-key-id",
                    "CLOUDTALK_KEY_SECRET": "synthetic-key-secret",
                    "CLOUDTALK_MCP_USE_KEYRING": "0",
                    "CLOUDTALK_MCP_TRANSPORT": "stdio",
                    "HOME": str(tmp_path),
                },
                error_probe=error_probe,
            )

    return factory
