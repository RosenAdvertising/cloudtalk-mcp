# Changelog

All notable changes to this project are recorded here. Versions follow [Semantic Versioning](https://semver.org/).

## 0.3.0

Not yet published to PyPI.

### Added

- Server instructions that state the read, write and delete scope, the paging rule and the error codes.
- The four standard MCP tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) and a title on each of the 12 tools.
- A description on every tool parameter.
- A `meta` object on list responses with `returned`, `requested_limit`, `page`, `has_more` and, while more may follow, `next_page`.
- Reference resources `cloudtalk://capabilities`, `cloudtalk://guide/workflows` and `cloudtalk://reference/safety`.
- Error codes on every expected failure: `AUTH_FAILED`, `PERMISSION_DENIED`, `NOT_FOUND`, `VALIDATION_ERROR`, `RATE_LIMITED`, `UPSTREAM_ERROR`, `TIMEOUT` and `UNSUPPORTED`.
- Three more client setup examples in the README.
- Stateless Streamable HTTP mode, which reached the source after the 0.2.0 release.

### Changed

- **Error text.** An expected failure now reads `CODE: what happened. What to do next.` It no longer starts with `Error executing tool <name>:`. Unexpected failures are still masked as `Error executing tool <name>`.
- **Timeouts.** A request that times out reports `TIMEOUT`. Other connection failures report `UPSTREAM_ERROR`.
- **Vendor statuses.** HTTP 400 and 422 report `VALIDATION_ERROR`. HTTP 405 and 501 report `UNSUPPORTED`.
- **Resource errors.** A resource read that fails for a known reason returns the same coded text as a tool. Other failures return `UPSTREAM_ERROR: CloudTalk resource could not be read. Check connectivity and try again.`
- **Prompts.** `missed_call_review` and `agent_performance_brief` now require `date_from` and `date_to` (YYYY-MM-DD). `call_quality_review` accepts digits only for `call_id`. Each prompt has Goal, Steps, Coverage, Output and Limits sections and requires a partial label when paging stops early.
- **Safety resource.** `cloudtalk://security-notes` stays and now returns the same content as `cloudtalk://reference/safety`.
- Tool descriptions state paging limits, where IDs come from and what each write overwrites.

### Unchanged

- Tool names and tool parameters. No tool gained or lost a parameter.
- The `cloudtalk://numbers` and `cloudtalk://agents` resources.

## 0.2.0

- Earlier release, available on PyPI. It predates HTTP mode.
