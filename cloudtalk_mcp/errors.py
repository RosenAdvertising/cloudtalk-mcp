"""Safe, user-actionable errors for CloudTalk tool calls.

Every expected failure has one public shape: ``CODE: what happened. What to
do next.`` The text is fixed in this module. It never carries a CloudTalk
response body, a request URL, a header or a credential.
"""

from mcp.server.mcpserver.exceptions import ToolError

ERROR_CODES = (
    "AUTH_FAILED",
    "PERMISSION_DENIED",
    "NOT_FOUND",
    "VALIDATION_ERROR",
    "RATE_LIMITED",
    "UPSTREAM_ERROR",
    "TIMEOUT",
    "UNSUPPORTED",
)

REQUEST_TIMEOUT_SECONDS = 30


class CloudTalkToolError(ToolError):
    """A failure with deliberately safe client-visible text."""

    code = "UPSTREAM_ERROR"

    def __init__(self, what: str, next_step: str) -> None:
        super().__init__(f"{self.code}: {what} {next_step}")


class MissingCredentialsError(CloudTalkToolError):
    code = "AUTH_FAILED"

    def __init__(self) -> None:
        super().__init__(
            "CloudTalk credentials are missing.",
            "Set CLOUDTALK_KEY_ID and CLOUDTALK_KEY_SECRET, or run "
            "cloudtalk-mcp-setup.",
        )


class AuthorizationError(CloudTalkToolError):
    code = "AUTH_FAILED"

    def __init__(self) -> None:
        super().__init__(
            "CloudTalk authorization was rejected.",
            "Re-run cloudtalk-mcp-setup; do not retry with the same key.",
        )


class PermissionDeniedError(CloudTalkToolError):
    code = "PERMISSION_DENIED"

    def __init__(self) -> None:
        super().__init__(
            "The connected CloudTalk account lacks permission for this action.",
            "Ask a CloudTalk administrator for access, or re-run "
            "cloudtalk-mcp-setup if the key changed.",
        )


class NotFoundError(CloudTalkToolError):
    code = "NOT_FOUND"

    def __init__(self, lookup: str = "") -> None:
        tools = lookup or "list_contacts, list_calls or list_agents"
        super().__init__(
            "The requested CloudTalk record was not found.",
            f"Look up a current ID with {tools}, then try again.",
        )


class InvalidArgumentError(CloudTalkToolError):
    """A named argument failed a local check before any CloudTalk request."""

    code = "VALIDATION_ERROR"

    def __init__(self, parameter: str, expected: str) -> None:
        self.field = parameter
        self.expected = expected
        super().__init__(f"Invalid argument '{parameter}'.", f"Use {expected}.")


class RejectedRequestError(CloudTalkToolError):
    """CloudTalk refused the submitted values (HTTP 400 or 422)."""

    code = "VALIDATION_ERROR"

    def __init__(self, status_code: int, reason: str) -> None:
        super().__init__(
            f"CloudTalk rejected the request values (HTTP {status_code}, {reason}).",
            "Check each argument, such as YYYY-MM-DD dates and E.164 phone "
            "numbers, then try again.",
        )


class RateLimitError(CloudTalkToolError):
    code = "RATE_LIMITED"

    def __init__(self, retry_hint: str) -> None:
        super().__init__(
            "CloudTalk rate limit reached and the server did not retry.", retry_hint
        )


class UpstreamHTTPError(CloudTalkToolError):
    code = "UPSTREAM_ERROR"

    def __init__(self, status_code: int, reason: str) -> None:
        super().__init__(
            f"CloudTalk API returned HTTP {status_code} ({reason}).",
            "Try again later; the server does not retry on its own.",
        )


class UnsupportedOperationError(CloudTalkToolError):
    """CloudTalk reports that the operation does not exist for this account."""

    code = "UNSUPPORTED"

    def __init__(self, status_code: int) -> None:
        super().__init__(
            "CloudTalk does not offer this operation for the connected account "
            f"(HTTP {status_code}).",
            "Use another tool or check the plan in CloudTalk; a retry will not help.",
        )


class UpstreamResponseError(CloudTalkToolError):
    code = "UPSTREAM_ERROR"

    def __init__(self) -> None:
        super().__init__(
            "CloudTalk API returned an unreadable response.",
            "Check the result in CloudTalk before retrying.",
        )


class TransportError(CloudTalkToolError):
    """No usable answer arrived. A write may or may not have been applied."""

    def __init__(self, *, write: bool, timeout: bool = False) -> None:
        self.code = "TIMEOUT" if timeout else "UPSTREAM_ERROR"
        if timeout:
            what = f"CloudTalk did not answer within {REQUEST_TIMEOUT_SECONDS} seconds"
        elif write:
            what = "CloudTalk request could not be confirmed"
        else:
            what = "CloudTalk connection failed"
        if write:
            super().__init__(
                f"{what} and the operation outcome is unknown.",
                "Check whether it completed before retrying.",
            )
        elif timeout:
            super().__init__(f"{what}.", "Try again, or narrow the request.")
        else:
            super().__init__(f"{what}.", "Check connectivity and try again.")


class ResourceReadError(CloudTalkToolError):
    """Fixed public message for failures while resolving an MCP resource."""

    code = "UPSTREAM_ERROR"

    def __init__(self) -> None:
        super().__init__(
            "CloudTalk resource could not be read.",
            "Check connectivity and try again.",
        )
