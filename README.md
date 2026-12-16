<p align="center"><a href="https://rosenadvertising.com/datalink/?utm_source=github&utm_medium=readme-banner&utm_campaign=cloudtalk-mcp"><img src="https://image.rosenadvertising.com/datalink/readme-banner-v2.png" alt="Ask about hosting with DataLink by Rosen Advertising." width="100%"></a></p>

# CloudTalk MCP server

Intake teams can use a Model Context Protocol (MCP) client to review CloudTalk calls.

Ask _“Which calls did we miss on 5 January 2026?”_ The client can run this read.

```text
list_calls(date_from="2026-01-05", date_to="2026-01-05", status="missed", limit=2)
```

This synthetic result shows two missed calls. Each record shows three fields.

```json
{
  "responseData": {
    "itemsCount": 2,
    "pageCount": 1,
    "pageNumber": 1,
    "limit": 2,
    "data": [
      {
        "Cdr": {
          "id": "1002",
          "started_at": "2026-01-05T09:14:00+00:00",
          "public_external": "+12025550143"
        }
      },
      {
        "Cdr": {
          "id": "1005",
          "started_at": "2026-01-05T16:40:00+00:00",
          "public_external": "+12025550188"
        }
      }
    ]
  },
  "meta": { "returned": 2, "requested_limit": 2, "page": 1, "has_more": false }
}
```

[![CI](https://github.com/RosenAdvertising/cloudtalk-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/RosenAdvertising/cloudtalk-mcp/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/cloudtalk-mcp.svg)](https://pypi.org/project/cloudtalk-mcp/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## What it does

CloudTalk MCP server connects MCP clients to [CloudTalk](https://www.cloudtalk.io), the cloud call center platform. It is built for law firm intake and office managers who want answers about calls without opening the CloudTalk dashboard.

- **Recover missed calls.** List missed calls in a date window, page by page, and match the callers to contacts.
- **Review one call.** Read a call's details, including recording, call flow and notes where CloudTalk provides them.
- **Report call coverage.** Count answered and missed calls per agent, with the number of calls actually read.
- **Keep contacts current.** Create, update and delete contacts.
- **Start a callback.** Place an outbound call from an agent to a number.

## Scope and limits

**12 tools** (8 read · 3 write · 1 delete · 0 unavailable) · **3 prompts** · **6 resources**

- **What it can change.** It creates and updates contacts, deletes contacts for good, and places outbound calls on live phone lines. The server cannot edit agents, numbers, call records or recordings.
- **Pages.** Each list tool returns one page of 25 records by default, up to 100. `meta` reports `returned`, `requested_limit`, `page` and `has_more`. Follow `meta.next_page` while `has_more` is `true` or `null`. Stop when it is `false`. Without a page count, continue until a page returns fewer records than `limit`.
- **Coverage.** Page calls and agents separately. Missed calls can appear on later pages. If either list stops early or `meta.truncated` is true, label results **partial** and report the pages and records read.
- **Filters.** CloudTalk filters `list_calls` by `date_from`, `date_to` (YYYY-MM-DD) and `status`. Send both dates and keep the same filters and limit on each page. Agents, contacts and numbers have no date or status filter, so page and filter locally.
- **Live statistics.** `get_call_statistics` shows today's call groups. Use `list_calls` for historical reports.
- **Rate limits.** CloudTalk limits API requests. The server returns `RATE_LIMITED` with retry guidance and leaves retries to the client.
- **Approval.** Every tool carries the four standard MCP tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`). Tools take no extra approval argument. Your MCP client's approval settings and the permissions of your CloudTalk API key decide what runs.
- **Protocol.** MCP specification 2026-07-28, with earlier protocol versions served on the same endpoints. Built on the `mcp` Python SDK, version 2.3 or later and below 3.
- **Release lag.** `pip install cloudtalk-mcp` installs version 0.2.0 from PyPI. That release predates HTTP mode and the 0.3.0 changes described here (see [CHANGELOG.md](CHANGELOG.md)). Install from source for the behaviour this README describes.

## Install

- Python 3.10 or later
- A CloudTalk account with API access, a Key ID and a Key Secret
- An MCP client from [Connect a client](#connect-a-client)

Install [uv](https://docs.astral.sh/uv/), then clone the repository and install its locked dependencies.

```bash
git clone https://github.com/RosenAdvertising/cloudtalk-mcp.git
cd cloudtalk-mcp
uv sync --locked
```

Run the guided setup from your clone.

```bash
uv run --locked cloudtalk-mcp-setup
```

Setup prompts for your Key ID and Key Secret, stores them (see [Security and privacy](#security-and-privacy)), and then checks the connection by reading one agent from your account. Find both values at **app.cloudtalk.io → Settings → API**.

The server reads these environment variables. A variable set in the process environment takes precedence over a stored value.

| Variable                    | Required | Default                 | Purpose                                                                                      |
| --------------------------- | -------- | ----------------------- | -------------------------------------------------------------------------------------------- |
| `CLOUDTALK_KEY_ID`          | Yes      | Stored value from setup | CloudTalk API key ID, for example `<your-key-id>`.                                           |
| `CLOUDTALK_KEY_SECRET`      | Yes      | Stored value from setup | CloudTalk API key secret. Sent with the key ID as HTTP Basic authentication.                 |
| `CLOUDTALK_MCP_USE_KEYRING` | No       | `1`                     | Set to `0` (or `false`, `no`, `off`) to skip the OS keyring and use the `.env` file instead. |

HTTP mode adds five more variables, listed under [HTTP mode](#http-mode).

## Connect a client

Each block starts the same command. Replace `/absolute/path/to/cloudtalk-mcp` with the path of your clone. Credentials come from setup, so no secret goes into a client file.

### Claude Desktop

Add the server to `claude_desktop_config.json` (`~/Library/Application Support/Claude/` on macOS, `%APPDATA%\Claude\` on Windows), then restart Claude Desktop.

```json
{
  "mcpServers": {
    "cloudtalk": {
      "command": "uv",
      "args": [
        "run",
        "--locked",
        "--directory",
        "/absolute/path/to/cloudtalk-mcp",
        "cloudtalk-mcp"
      ]
    }
  }
}
```

### Claude Code

```bash
claude mcp add cloudtalk -- uv run --locked --directory /absolute/path/to/cloudtalk-mcp cloudtalk-mcp
```

### Cursor

Add the server to `.cursor/mcp.json` in a project, or to `~/.cursor/mcp.json` for every project.

```json
{
  "mcpServers": {
    "cloudtalk": {
      "command": "uv",
      "args": [
        "run",
        "--locked",
        "--directory",
        "/absolute/path/to/cloudtalk-mcp",
        "cloudtalk-mcp"
      ]
    }
  }
}
```

### Codex

Add the server to `~/.codex/config.toml`.

```toml
[mcp_servers.cloudtalk]
command = "uv"
args = ["run", "--locked", "--directory", "/absolute/path/to/cloudtalk-mcp", "cloudtalk-mcp"]
```

## Verify

```bash
uv run --locked cloudtalk-mcp-verify
```

A pass prints `Connection successful.` and exits with status 0. The check uses your stored credentials to read one agent from CloudTalk. A failed check exits with status 1. For a known failure, look up the code after `Error:` in [Troubleshooting](#troubleshooting).

## Tools

The server registers 12 tools. R means read, W means write and D means delete.

<!-- BEGIN tools -->

| Tool                  | Class | What it does                                                                      |
| --------------------- | ----- | --------------------------------------------------------------------------------- |
| `who_am_i`            | R     | Check the connection and return the first agent's name, email, ID and agent count |
| `list_agents`         | R     | List one page of agents                                                           |
| `list_calls`          | R     | List one page of calls, filtered by date window and status                        |
| `get_call`            | R     | Get one call's details, including recording and notes where present               |
| `initiate_call`       | W     | Place an outbound call from an agent on a live phone line                         |
| `list_contacts`       | R     | List one page of contacts, optionally narrowed by a keyword                       |
| `get_contact`         | R     | Get one contact                                                                   |
| `create_contact`      | W     | Create a contact                                                                  |
| `update_contact`      | W     | Update a contact, overwriting the fields sent                                     |
| `delete_contact`      | D     | Delete a contact for good                                                         |
| `list_numbers`        | R     | List one page of the account's phone numbers                                      |
| `get_call_statistics` | R     | Get live call-group statistics for today (answered, unanswered, abandon rate)     |

<!-- END tools -->

## Prompts

All three prompts describe read workflows. Each asks for the number of records read and a partial label if paging stops early.

<!-- BEGIN prompts -->

| Prompt                    | Arguments              | What it does                                                            |
| ------------------------- | ---------------------- | ----------------------------------------------------------------------- |
| `missed_call_review`      | `date_from`, `date_to` | Rank the callers whose calls were missed in a date window               |
| `call_quality_review`     | `call_id`              | Review one call and say what follow-up it needs                         |
| `agent_performance_brief` | `date_from`, `date_to` | Report call volume and outcomes per agent, with the calls actually read |

<!-- END prompts -->

Dates use YYYY-MM-DD. A malformed argument is rejected before any CloudTalk request.

## Resources

The first four resources use local reference data. The last two each read one page from CloudTalk.

<!-- BEGIN resources -->

| Resource                       | Type     | What it holds                                                                     |
| ------------------------------ | -------- | --------------------------------------------------------------------------------- |
| `cloudtalk://capabilities`     | JSON     | Tool counts, each tool's class, group and paging contract, generated at read time |
| `cloudtalk://guide/workflows`  | Markdown | ID lookups, filters per list tool, the paging rule and short recipes              |
| `cloudtalk://reference/safety` | Markdown | Credentials, tool effects, error codes, retry and logging behaviour               |
| `cloudtalk://security-notes`   | Markdown | Earlier address of the safety reference, kept with the same content               |
| `cloudtalk://numbers`          | JSON     | First page of phone numbers, up to 100                                            |
| `cloudtalk://agents`           | JSON     | First page of agents, up to 100                                                   |

<!-- END resources -->

## Safety

Write and delete tools act on your live CloudTalk account as soon as they are called.

| Applies to       | readOnlyHint | destructiveHint | idempotentHint | openWorldHint | Why                                                        |
| ---------------- | ------------ | --------------- | -------------- | ------------- | ---------------------------------------------------------- |
| Each read tool   | true         | false           | true           | true          | It changes nothing                                         |
| `create_contact` | false        | false           | false          | true          | A repeat creates a second contact                          |
| `update_contact` | false        | true            | true           | true          | It overwrites the fields sent                              |
| `delete_contact` | false        | true            | false          | true          | It is permanent, and a repeat is answered with `NOT_FOUND` |
| `initiate_call`  | false        | true            | false          | true          | It rings real people, and a repeat places another call     |

Annotations help your client decide which calls to allow. CloudTalk enforces the API key's permissions. Use a key with only the permissions your firm needs.

### HTTP mode

Stdio is the default. Set `CLOUDTALK_MCP_TRANSPORT=streamable-http` to serve the stateless Streamable HTTP transport from MCP specification 2026-07-28 at `/mcp`. Each request stands alone without an initialization handshake or `Mcp-Session-Id`. Clients on earlier protocol versions are served on the same endpoint.

> **Security: this endpoint has no authentication and no TLS.** Anyone who can reach the port can run every tool, including write and delete tools, with this server's CloudTalk credentials. Keep the default loopback bind (`127.0.0.1`), or put the server behind your own authenticating TLS proxy on a private network. `CLOUDTALK_MCP_ALLOWED_HOSTS` and `CLOUDTALK_MCP_ALLOWED_ORIGINS` protect against browser DNS rebinding. They do not authenticate callers. Set connection and idle timeouts on the proxy because a legacy-style `GET /mcp` with `Accept: text/event-stream` holds a stream open until the client disconnects.

| Variable                        | Default     | Purpose                                                                                                                                                                                                                                                 |
| ------------------------------- | ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `CLOUDTALK_MCP_TRANSPORT`       | `stdio`     | `stdio` or `streamable-http`. A set but empty value selects `stdio`.                                                                                                                                                                                    |
| `CLOUDTALK_MCP_HOST`            | `127.0.0.1` | Bind address. `127.0.0.1`, `localhost` and `::1` use the SDK's built-in Host and Origin checks; any other value requires `CLOUDTALK_MCP_ALLOWED_HOSTS`.                                                                                                 |
| `PORT`                          | `8080`      | Port; must be an integer.                                                                                                                                                                                                                               |
| `CLOUDTALK_MCP_ALLOWED_HOSTS`   | unset       | Comma-separated `Host` header values accepted on a non-loopback bind, such as `mcp.example.com:8080` or `mcp.example.com:*`.                                                                                                                            |
| `CLOUDTALK_MCP_ALLOWED_ORIGINS` | unset       | Comma-separated `Origin` values accepted on a non-loopback bind, such as `https://client.example.com`. Requests without an `Origin` header are accepted; with this unset on a non-loopback bind, a request that carries an `Origin` header is rejected. |

CloudTalk credentials come from the same configuration as stdio, never from the request.

```bash
CLOUDTALK_MCP_TRANSPORT=streamable-http PORT=8080 uv run --locked cloudtalk-mcp
```

Point the MCP client at `http://127.0.0.1:8080/mcp`.

## Security and privacy

**Where credentials live.** By default they are stored in your operating system's native secret store through the cross-platform [`keyring`](https://github.com/jaraco/keyring) library, under the service name `cloudtalk-mcp`:

| OS      | Backend                                  |
| ------- | ---------------------------------------- |
| macOS   | Keychain                                 |
| Windows | Credential Manager                       |
| Linux   | Secret Service (GNOME Keyring / KWallet) |

On a host with no keyring backend, or when `CLOUDTALK_MCP_USE_KEYRING=0`, credentials fall back to a `~/.cloudtalk-mcp/.env` file. On POSIX the file is created with `0600` permissions and a write fails closed if private permissions cannot be set. On Windows the file sits in the user's profile under Windows' default per-user access rules.

A credential already present in the server process environment takes precedence. Otherwise the client checks the OS keyring, then the `.env` file. Restart the MCP server after changing credentials it has already loaded. To use another secret store, install a `keyring` backend such as [`keyrings.cryptfile`](https://pypi.org/project/keyrings.cryptfile/) and select it with the standard `PYTHON_KEYRING_BACKEND` environment variable. See the [keyring configuration docs](https://github.com/jaraco/keyring#configuring).

**Where data goes.** The server uses HTTPS with HTTP Basic authentication. It contacts `my.cloudtalk.io` for agents, calls, contacts, numbers and statistics, and `analytics-api.cloudtalk.io` for `get_call`. Results go to your MCP client and nowhere else. Redirects are never followed.

**What is logged.** Logs go to standard error. They hold a fixed reason and an HTTP status. They never hold credentials, request or response bodies, call content or contact data. Error messages follow the same rule.

**Privilege.** Call recordings and contact data may hold attorney-client privileged communications. Keep call content inside firm-approved systems.

**Reporting a vulnerability.** Follow the [private reporting instructions](SECURITY.md). Keep credentials and call data out of reports.

## Troubleshooting

For expected failures the tool returns an MCP error result (`isError`) in the form `CODE: what happened. What to do next.` Error messages omit CloudTalk response bodies, request addresses and credentials.

| Code                | When it appears                                                               | What to do                                                                            |
| ------------------- | ----------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| `AUTH_FAILED`       | Credentials are missing, or CloudTalk answered HTTP 401                       | Run `cloudtalk-mcp-setup` again. Do not retry with the same key.                      |
| `PERMISSION_DENIED` | CloudTalk answered HTTP 403                                                   | Ask a CloudTalk administrator for access.                                             |
| `NOT_FOUND`         | CloudTalk answered HTTP 404                                                   | Look the ID up again with the list tool named in the message.                         |
| `VALIDATION_ERROR`  | An argument failed a local check, or CloudTalk answered HTTP 400 or 422       | Fix the argument named in the message, or the value format.                           |
| `RATE_LIMITED`      | CloudTalk answered HTTP 429                                                   | Wait the time in the message (10 seconds when CloudTalk names none), then retry once. |
| `UPSTREAM_ERROR`    | Another HTTP error, a redirect, an unreadable response or a failed connection | Try again later. After a write, check the result in CloudTalk first.                  |
| `TIMEOUT`           | No answer within 30 seconds                                                   | Retry a read. After a write, check the result in CloudTalk first.                     |
| `UNSUPPORTED`       | CloudTalk answered HTTP 405 or 501                                            | Do not retry. Check what your CloudTalk plan includes.                                |

Anything unexpected returns `Error executing tool <name>` with no detail. The server sends each request once and leaves any retry to you.

### Common problems

- **Authentication fails.** Run `uv run --locked cloudtalk-mcp-verify`. If it reports `AUTH_FAILED`, run setup again with a current Key ID and Key Secret from **app.cloudtalk.io → Settings → API**.
- **The server is not listed in the client.** Check that the path after `--directory` is absolute and points at your clone, that `uv` is on the client's `PATH`, and that you restarted the client after editing its file.
- **Rate limiting.** Wait the time in the `RATE_LIMITED` message. Page with `limit=100` to make fewer requests.
- **The client reports a JSON or "unexpected token" error.** Stdio carries only protocol messages on standard output. Do not wrap the command in a script that prints to standard output.
- **HTTP mode does not start.** The server exits with a message when `CLOUDTALK_MCP_TRANSPORT` is neither `stdio` nor `streamable-http`, when `PORT` is not an integer, or when a non-loopback `CLOUDTALK_MCP_HOST` is set without `CLOUDTALK_MCP_ALLOWED_HOSTS`.
- **A count looks too low.** One page was read. Keep paging until `meta.has_more` is false.

The server can start without credentials. Each tool reports missing credentials when called.

## Development

The test suite runs offline and needs no CloudTalk account. CloudTalk is replaced by a synthetic in-memory account.

```bash
uv sync --locked
uv run --locked pytest -q
uv run --locked pytest -q tests/test_gold_standard_contract.py
uv run --locked ruff check .
```

`tests/test_gold_standard_contract.py` is a shared contract test. It checks the live registry against the instructions, prompts, resources and annotations, and it starts the server over stdio. Its body below the marker line is pinned by hash, so leave it unformatted.

Reads use GET, contact creation uses PUT on `/contacts/add.json`, contact updates and call initiation use POST, and deletes use DELETE. Contact phone numbers and emails are sent as `ContactNumber` and `ContactEmail` arrays.

CI runs the suite on every push and pull request to `main`.

## License

MIT. See [LICENSE](LICENSE).

Built and maintained by [Rosen Advertising](https://rosenadvertising.com/).
Ask about hosting with [DataLink](https://rosenadvertising.com/datalink/?utm_source=github&utm_medium=readme-footer&utm_campaign=cloudtalk-mcp).
