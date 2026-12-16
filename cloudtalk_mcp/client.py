#!/usr/bin/env python3
import base64
import logging
import math
import os
import re
from typing import Any
from urllib.parse import quote

import requests

from cloudtalk_mcp import credentials
from cloudtalk_mcp.errors import (
    REQUEST_TIMEOUT_SECONDS,
    AuthorizationError,
    InvalidArgumentError,
    MissingCredentialsError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    RejectedRequestError,
    TransportError,
    UnsupportedOperationError,
    UpstreamHTTPError,
    UpstreamResponseError,
)

BASE_URL = "https://my.cloudtalk.io/api"
ANALYTICS_BASE_URL = "https://analytics-api.cloudtalk.io/api"
logger = logging.getLogger(__name__)


DEFAULT_RETRY_AFTER_SECONDS = 10


def _retry_hint(resp, default=DEFAULT_RETRY_AFTER_SECONDS):
    try:
        raw = resp.headers.get("Retry-After", default)
        numeric = float(raw)
        if not math.isfinite(numeric) or numeric <= 0:
            raise ValueError
        seconds = math.ceil(numeric)
        return f"Retry after {seconds} seconds."
    except (TypeError, ValueError, OverflowError):
        pass
    return "Retry after a short delay."


_SAFE_VENDOR_REASONS = {
    "invalid_request": "invalid request",
    "not_found": "record not found",
    "permission_denied": "permission denied",
    "unauthorized": "authorization rejected",
    "rate_limit_exceeded": "rate limit exceeded",
    "validation_error": "request validation failed",
    "internal_error": "upstream service error",
    "service_unavailable": "service unavailable",
}


def _safe_vendor_reason(resp) -> str:
    """Return only a fixed generic reason from a deliberately small allowlist."""
    try:
        payload = resp.json()
    except ValueError:
        return "request rejected"
    if not isinstance(payload, dict):
        return "request rejected"
    candidates = [payload.get("code"), payload.get("error")]
    nested = payload.get("responseData")
    if isinstance(nested, dict):
        candidates.extend([nested.get("code"), nested.get("error")])
    for value in candidates:
        if isinstance(value, str) and value in _SAFE_VENDOR_REASONS:
            return _SAFE_VENDOR_REASONS[value]
    return "request rejected"


def _json_response(resp):
    try:
        return resp.json()
    except ValueError:
        logger.warning(
            "cloudtalk_request_rejected reason=upstream_non_json status_code=%s",
            resp.status_code,
        )
        raise UpstreamResponseError() from None


def _cap_response_data(response: Any, limit: int, *, page: int = 1) -> dict:
    """Bound the page and add coverage metadata without mutating vendor data."""
    if not isinstance(response, dict):
        raise UpstreamResponseError()
    nested = response.get("responseData")
    container = (
        nested
        if isinstance(nested, dict) and isinstance(nested.get("data"), list)
        else response
    )
    rows = container.get("data")
    if not isinstance(rows, list):
        raise UpstreamResponseError()

    data = rows[:limit]
    page_count = container.get("pageCount")
    # An explicit next page wins even when the vendor returned a short page.
    # Without a page count, a full page leaves coverage unknown.
    has_more: bool | None = None
    if type(page_count) is int and page_count >= page:
        has_more = page < page_count
    elif len(data) < limit:
        has_more = False
    meta: dict[str, Any] = {
        "returned": len(data),
        "requested_limit": limit,
        "page": page,
        "has_more": has_more,
    }
    if has_more is not False:
        meta["next_page"] = page + 1
    if len(rows) > limit:
        meta["truncated"] = True
        meta["hint"] = (
            "Report partial coverage. Narrow the query or increase the limit."
        )

    bounded = {**container, "data": data}
    if container is response:
        return {**bounded, "meta": meta}
    return {**response, "responseData": bounded, "meta": meta}


def _path_id(value, parameter: str) -> str:
    """Validate a plain identifier before URL quoting or any HTTP request."""
    expected = (
        "a non-empty plain identifier of ASCII letters, digits, hyphens, "
        "underscores, periods or tildes that is not a lone dot or a double dot"
    )
    if (
        isinstance(value, bool)
        or not isinstance(value, (str, int))
        or str(value) in {".", ".."}
        or re.fullmatch(r"[A-Za-z0-9._~-]+", str(value)) is None
    ):
        raise InvalidArgumentError(parameter, expected)
    return quote(str(value), safe="")


class CloudTalkClient:
    def __init__(self):
        # Resolve only when a client is needed; importing the MCP server must not
        # consult keyring or the fallback credential file.
        credentials.load_into_environ(["CLOUDTALK_KEY_ID", "CLOUDTALK_KEY_SECRET"])
        key_id = os.environ.get("CLOUDTALK_KEY_ID", "")
        key_secret = os.environ.get("CLOUDTALK_KEY_SECRET", "")
        if not key_id or not key_secret:
            logger.warning("cloudtalk_request_rejected reason=credentials_missing")
            raise MissingCredentialsError() from None
        basic_auth = base64.b64encode(f"{key_id}:{key_secret}".encode()).decode()
        self.session = requests.Session()
        self.timeout = REQUEST_TIMEOUT_SECONDS
        self.session.headers.update(
            {
                "Authorization": f"Basic {basic_auth}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )

    def _url(self, path: str) -> str:
        """Build a my.cloudtalk.io API URL. Appends .json if not already present."""
        clean = path.lstrip("/")
        if not clean.endswith(".json"):
            clean = clean + ".json"
        return f"{BASE_URL}/{clean}"

    def _analytics_url(self, path: str) -> str:
        """Build an analytics-api.cloudtalk.io URL (no .json suffix)."""
        return f"{ANALYTICS_BASE_URL}/{path.lstrip('/')}"

    def _request(
        self,
        method: str,
        url: str,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        lookup: str = "",
    ) -> Any:
        write = method.upper() not in {"GET", "HEAD", "OPTIONS"}
        try:
            resp = self.session.request(
                method,
                url,
                params=params,
                json=json_body,
                timeout=getattr(self, "timeout", REQUEST_TIMEOUT_SECONDS),
                allow_redirects=False,
            )
        except requests.Timeout:
            logger.warning("cloudtalk_request_rejected reason=transport_timeout")
            raise TransportError(write=write, timeout=True) from None
        except requests.RequestException:
            logger.warning(
                "cloudtalk_request_rejected reason=transport_error",
            )
            raise TransportError(write=write) from None
        if resp.status_code == 401:
            logger.warning(
                "cloudtalk_request_rejected reason=upstream_unauthorized status_code=%s",
                resp.status_code,
            )
            raise AuthorizationError() from None
        if resp.status_code == 403:
            logger.warning(
                "cloudtalk_request_rejected reason=permission_denied status_code=403"
            )
            raise PermissionDeniedError() from None
        if resp.status_code == 404:
            raise NotFoundError(lookup) from None
        if resp.status_code == 429:
            raise RateLimitError(_retry_hint(resp)) from None
        if 300 <= resp.status_code < 400:
            logger.warning(
                "cloudtalk_request_rejected reason=unexpected_redirect status_code=%s",
                resp.status_code,
            )
            raise UpstreamHTTPError(resp.status_code, "unexpected redirect") from None
        if resp.status_code == 204:
            return {"success": True}
        if resp.status_code in {405, 501}:
            logger.warning(
                "cloudtalk_request_rejected reason=unsupported_operation status_code=%s",
                resp.status_code,
            )
            raise UnsupportedOperationError(resp.status_code) from None
        if not resp.ok:
            reason = _safe_vendor_reason(resp)
            logger.warning(
                "cloudtalk_request_rejected reason=upstream_error status_code=%s vendor_reason=%s",
                resp.status_code,
                reason,
            )
            if resp.status_code in {400, 422}:
                raise RejectedRequestError(resp.status_code, reason) from None
            raise UpstreamHTTPError(resp.status_code, reason) from None
        return _json_response(resp)

    def get(
        self, path: str, params: dict[str, Any] | None = None, lookup: str = ""
    ) -> Any:
        return self._request("GET", self._url(path), params=params, lookup=lookup)

    def post(self, path: str, body: Any = None, lookup: str = "") -> Any:
        return self._request("POST", self._url(path), json_body=body, lookup=lookup)

    def put(self, path: str, body: Any = None) -> Any:
        return self._request("PUT", self._url(path), json_body=body)

    def delete(self, path: str, lookup: str = "") -> Any:
        return self._request("DELETE", self._url(path), lookup=lookup)

    # --- Identity ---

    def who_am_i(self) -> dict:
        """Return account identity by pulling the first agent from the account."""
        resp = self.list_agents(page=1, limit=1)
        data = resp.get("responseData", resp)
        items = data.get("data", [])
        agent = items[0].get("Agent", items[0]) if items else {}
        return {
            "account": "CloudTalk",
            "agent_email": agent.get("email", "unknown"),
            "agent_name": f"{agent.get('firstname', '')} {agent.get('lastname', '')}".strip(),
            "agent_id": agent.get("id"),
            "total_agents": data.get("itemsCount"),
        }

    # --- Agents ---

    def list_agents(self, page=1, limit=25):
        response = self.get("/agents/index", params={"page": page, "limit": limit})
        return _cap_response_data(response, limit, page=page)

    # --- Calls ---

    def list_calls(self, page=1, limit=25, date_from="", date_to="", status=""):
        params: dict[str, Any] = {"page": page, "limit": limit}
        if date_from:
            params["date_from"] = date_from
        if date_to:
            params["date_to"] = date_to
        if status:
            params["status"] = status
        response = self.get("/calls/index", params=params)
        return _cap_response_data(response, limit, page=page)

    def get_call(self, call_id):
        """Get one call's details from the analytics API."""
        url = self._analytics_url(f"calls/{_path_id(call_id, 'call_id')}")
        return self._request("GET", url, lookup="list_calls")

    def initiate_call(self, agent_id, callee_number):
        body = {"agent_id": agent_id, "callee_number": callee_number}
        return self.post("/calls/create", body=body, lookup="list_agents")

    # --- Contacts ---

    def list_contacts(self, page=1, limit=25, query=""):
        params: dict[str, Any] = {"page": page, "limit": limit}
        if query:
            params["keyword"] = query
        response = self.get("/contacts/index", params=params)
        return _cap_response_data(response, limit, page=page)

    def get_contact(self, contact_id):
        return self.get(
            f"/contacts/show/{_path_id(contact_id, 'contact_id')}",
            lookup="list_contacts",
        )

    def create_contact(self, first_name, last_name="", phone="", email=""):
        # API requires a single `name` field; phone/email are array sub-objects.
        name = f"{first_name} {last_name}".strip() if last_name else first_name
        body: dict = {"name": name}
        if phone:
            body["ContactNumber"] = [{"public_number": phone}]
        if email:
            body["ContactEmail"] = [{"email": email}]
        return self.put("/contacts/add", body=body)

    def update_contact(
        self, contact_id, first_name="", last_name="", phone="", email=""
    ):
        body: dict = {}
        # name is required by the API; build from whichever name parts were given.
        name_parts = [p for p in [first_name, last_name] if p]
        if name_parts:
            body["name"] = " ".join(name_parts)
        if phone:
            body["ContactNumber"] = [{"public_number": phone}]
        if email:
            body["ContactEmail"] = [{"email": email}]
        if not body:
            return {"success": True, "message": "No fields to update"}
        return self.post(
            f"/contacts/edit/{_path_id(contact_id, 'contact_id')}",
            body=body,
            lookup="list_contacts",
        )

    def delete_contact(self, contact_id):
        return self.delete(
            f"/contacts/delete/{_path_id(contact_id, 'contact_id')}",
            lookup="list_contacts",
        )

    # --- Numbers ---

    def list_numbers(self, page=1, limit=25):
        response = self.get("/numbers/index", params={"page": page, "limit": limit})
        return _cap_response_data(response, limit, page=page)

    # --- Statistics ---

    def get_call_statistics(self):
        """Return real-time group statistics (answered/unanswered calls, abandon rate, etc.)."""
        return self.get("/statistics/realtime/groups")
