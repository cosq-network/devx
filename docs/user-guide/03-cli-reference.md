# CLI Reference for `devx`

`devx` provides a comprehensive command-line interface built with Typer. It supports both interactive developer workflows and headless automation for CI/CD runners.

---

## Command Overview

| Command | Summary |
|---|---|
| [`devx`](#1-devx-default-entrypoint) | Start the interactive TUI if no subcommand is given |
| [`devx ask`](#2-devx-ask) | Execute a coding or research task autonomously |
| [`devx init`](#3-devx-init) | Initialize project configuration and provider credentials |
| [`devx auth`](#4-devx-auth) | Sign in to supported OAuth providers and inspect or remove auth state |
| [`devx tui`](#5-devx-tui) | Explicitly launch the interactive Terminal User Interface |
| [`devx session`](#6-devx-session--devx-sessions) | Manage saved sessions, event logs, and the Dead Letter Queue |
| [`devx changes`](#7-devx-changes) | Inspect, accept, or reject journaled file changes |
| [`devx verify`](#8-devx-verify) | Verify workspace integrity and detect drift against journal hashes |
| [`devx scan-secrets`](#9-devx-scan-secrets) | Scan workspace or specific paths for leaked credentials |
| [`devx report`](#10-devx-report) | Generate PR-ready Markdown / JSON summary of a session or run |
| [`devx usage`](#11-devx-usage) | View itemized token consumption and estimated USD spend |
| [`devx audit`](#12-devx-audit) | Export audit trail containing events, changes, and approvals |
| [`devx doctor`](#13-devx-doctor) | Run local environment checks or remote SSH preflight diagnostics |
| [`devx health`](#14-devx-health) | Check component health, database integrity, and provider latencies |
| [`devx index`](#15-devx-index) | Build or watch local semantic search embeddings |
| [`devx metrics`](#16-devx-metrics) | Export Prometheus or JSON observability metrics |
| [`devx lab`](#17-devx-lab) | Spin up disposable remote workspace containers |
| [`devx team`](#18-devx-team) | Coordinate multi-agent team manifests and shared workspaces |
| [`devx review`](#19-devx-review) | Automated multi-perspective code review with local static analysis |
| [`devx design`](#20-devx-design) | Codebase topology, Mermaid diagrams, ADRs, and symbol research |
| [`devx test`](#21-devx-test) | Test-Impact Analysis (TIA), flakiness probing, and integration tests |
| [`devx ssh`](#22-devx-ssh) | Save, test, list, and remove SSH connections |
| [`devx remote`](#23-devx-remote) | Launch, list, and attach to detached sessions on an SSH host |
| [`devx infra-diagnose`](#24-devx-infra-diagnose) | Run approval-gated Linux host and service checks over SSH |
| [`devx reset`](#25-devx-reset) | Remove selected project, global, session, or cache state |

---

## Configuration precedence (where settings come from)

When `devx` loads settings (CLI/TUI), values are resolved in this order (highest wins):

1. **Environment variables** (`DEVX_*`, with legacy `DEV_*` fallbacks for some keys where supported)
2. **Workspace `.env`** file in the current workspace
3. **User global secrets/env**: `~/.devx/config.env` (API keys and related secrets)
4. **User global config (non-secret)**: `~/.devx/config.json`
5. **Project config (non-secret)**: `.devx/config.json` in the workspace
6. **Built-in defaults**

Notes:
- Keep API keys out of tracked files; prefer `~/.devx/config.env` or environment variables.
- Project JSON is intended for non-secret behavior (permissions, MCP, compaction, etc.). See [Extensibility](../extensibility.md).
- Running `devx init --global-only` writes non-secret settings to `~/.devx/config.json` while still using the workspace for `.env` placement as described by the command output.
- **Remote run artifacts (sensitivity):** Remote sessions write metadata, events, approvals, and logs under `~/.devx/remote_runs` on the remote host (for example `<session>.meta.json`, `<session>.events.jsonl`, `<session>.log`, approval files). These may contain task prompts, command targets (including shell commands), and command output. Approval `target` fields are logged as-is by the remote daemon; avoid passing secrets in command arguments and treat these files as sensitive—restrict filesystem access accordingly.

---

## 1. `devx` (Default Entrypoint)

Invoking `devx` (or its alias `dev`) without arguments in an interactive terminal automatically starts the full-screen Textual TUI.

```bash
# Launch interactive TUI
devx

# Legacy alias also supported
dev
```

If stdin/stdout are redirected or piped in non-interactive environments, running bare `devx` or `dev` displays the help banner.

---

## 2. `devx ask`

Execute an autonomous coding or analysis task.

```bash
devx ask [OPTIONS] PROMPT
```

### Arguments
- `PROMPT` *(required)*: The task description. May contain `@path/to/file` mentions.

### Options
- `--session <id|name>`: Continue an existing session or assign a custom session identifier.
- `-m, --mode <mode>`: Set operational mode: `code` (default), `architect`, `review`, `ask`.
- `--plan-only`: Run the Planner agent, display the implementation plan, and exit without modifying files or running commands.
- `--plan-first` / `--no-plan-first`: Prompt for plan confirmation before executing code changes. (Default: enabled for interactive terminals).
- `--approve-all`: Automatically approve all file writes and shell commands. **Use only in isolated/trusted containers.**
- `--remote <uri-or-name>`: Target a remote SSH workspace — a saved connection name/ID (`devx ssh add`) or a URI (e.g. `ssh://user@host/path` or `~/.ssh/config` alias).
- `--container <uri>`: Target an existing container workspace (e.g. `container://container_name/path`). Note: mutually exclusive with `--remote`.
- `--ssh-key <path>`: Path to custom private SSH key file.
- `--ssh-known-hosts <path>`: Custom `known_hosts` file path for strict host key verification.
- `--accept-new-keys`: Automatically accept and trust unseen host keys (useful for throwaway lab containers).
- `--json`: Output the final task result as machine-readable JSON.
- `--json-logs`: Output structured JSON logs with correlation IDs to stderr.

### Examples
```bash
# Standard refactoring task
devx ask "refactor database connection pool in @src/db.py"

# Preview architectural plan without modifying code
devx ask --plan-only "architect user notification microservice"

# Headless run in Docker container with auto-approvals
devx ask --approve-all --json "run pytest and format codebase"

# Remote execution on cloud server
devx ask "fix healthcheck in @app.py" --remote dev-box:/srv/app
```

---

## 3. `devx init`

Initialize configuration files in the current workspace.

```bash
devx init [OPTIONS]
```

### Options
- `-p, --provider <name>`: Runtime provider (`openai`, `openrouter`, `anthropic`, `gemini`, `google`, `ollama`, `baseten`). See [Getting Started: Supported Providers](01-getting-started.md#supported-providers) for provider setup and package requirements. Azure OpenAI is not supported by the current runtime.
- `-m, --model <id>`: Coding model identifier (e.g. `gpt-4o`, `claude-3-7-sonnet`, `openrouter/free`).
- `-k, --api-key <key>`: Provider API key.
- `-u, --base-url <url>`: Custom API base URL endpoint.
- `-e, --embeddings` / `--no-embeddings`: Enable local ONNX embeddings for semantic codebase indexing.
- `-y, --non-interactive`: Bypass the interactive TUI wizard and apply defaults or command flags directly.

  --global-only: Write configuration to the user global config at `~/.devx/config.json` instead of the workspace-local `.devx/config.json`. In this mode, the workspace path is used only for the `.env` file; all non-secret settings are stored globally.
### Examples
```bash
# Launch interactive TUI setup wizard
devx init

# Scripted non-interactive onboarding
devx init --provider openrouter --model openrouter/free --api-key "$OPENROUTER_API_KEY" -y

# Write to global config instead of workspace config
devx init --global-only --provider openai --model gpt-4o --api-key "$OPENAI_API_KEY" -y
```

---

## 4. `devx auth`

Authenticate with supported providers.

```bash
devx auth login openrouter [--no-browser] [--timeout SEC]
devx auth status
devx auth logout openrouter
```

- `login openrouter`: Runs OAuth PKCE in browser, captures loopback callback, exchanges code for API key, and saves it to devx config.
- `--no-browser`: Prints the sign-in URL and allows manual callback URL/code paste (headless fallback).
- `status`: Shows active provider/model and masked key status.
- `logout openrouter`: Removes the stored OpenRouter API key when OpenRouter is the active provider.

---

## 5. `devx tui`

Explicitly launch the interactive terminal user interface.

```bash
devx tui [--session <id>]
```

### Options
- `--session <id>`: Resume an existing session inside the TUI.

---

## 6. `devx session` / `devx sessions`

Manage sessions, event logs, and the Dead Letter Queue (DLQ).

```bash
# List all saved sessions
devx session list
devx sessions

# Fork current or target session into a new branch
devx session fork <SESSION_ID> [--name <BRANCH_NAME>]

# Visualize the conversation tree hierarchy
devx session tree

# Compact historical messages into a milestone summary to bound tokens
devx session compact <SESSION_ID>

# Rename an existing session
devx session rename <SESSION_ID> --name <NEW_NAME>

# Delete a session and its associated events
devx session delete <SESSION_ID>

# View structured timeline of events for a session
devx session events <SESSION_ID>

# Export session data to JSON file
devx session export <SESSION_ID> --path <BACKUP_FILE>

# Import session data from JSON file
devx session import --path <BACKUP_FILE> [--name <NAME>]

# Inspect failed runs in Dead Letter Queue
devx session dlq

# Retry a failed DLQ entry
devx session dlq-retry <ENTRY_ID>

# Discard a DLQ entry
devx session dlq-remove <ENTRY_ID>
```

---

## 7. `devx changes`

Inspect and govern file changes stored in the SQLite change journal.

```bash
devx changes [ACTION] [OPTIONS]
```

### Actions
- `list`: Show all files modified in the latest run (or specified `--run`).
- `diff [PATH]`: Show the unified diff for all changes or a specific file.
- `accept [PATH]`: Accept and confirm modified files.
- `reject [PATH]`: Revert a modified file back to its exact pre-run hash.
- `undo`: Revert all changes made during the latest run.
- `summary`: View a high-level table of modified files, lines added, and lines removed.

### Options
- `--run <id>`: Target a specific run ID instead of the most recent run.
- `--remote <uri-or-name>`: Target a remote SSH workspace.
- `--container <uri>`: Target a container workspace.

### Examples
```bash
# List what the agent touched in the last run
devx changes list

# Revert a single file without discarding other work
devx changes reject src/auth.py

# Roll back the entire run
devx changes undo
```

---

## 8. `devx verify`

Detect workspace drift by checking current file hashes against the change journal.

```bash
devx verify [OPTIONS]
```

### Options
- `--run <id>`: Restrict verification to a single run.
- `--remote <uri-or-name>`: Verify a remote SSH workspace.
- `--container <uri>`: Verify a container workspace.
- `--json`: Output machine-readable verification statuses.

### Exit Codes & Statuses
- `0`: All files are `intact` (matches post-run state) or `reverted` (cleanly rolled back).
- `1`: One or more files are in `conflict` (modified after the agent run) or `missing` (deleted). Ideal for CI gating.

---

## 9. `devx scan-secrets`

Scan files for leaked credentials, tokens, and private keys.

```bash
devx scan-secrets [PATH] [--json]
```

### Arguments & Options
- `PATH`: File or directory to scan (default: entire workspace).
- `--json`: Output findings as a JSON list.

### Behavior
Scans for OpenAI keys (`sk-...`), GitHub tokens (`ghp_...`), AWS access keys (`AKIA...`), Slack tokens, Anthropic keys, and PEM private keys. Exits `1` if any secrets are discovered.

---

## 10. `devx report`

Generate a consolidated PR-ready Markdown or JSON summary of a session or run.

```bash
devx report IDENTIFIER [OPTIONS]
```

### Arguments & Options
- `IDENTIFIER`: Session ID, session name, or run ID.
- `-o, --out <path>`: Write the Markdown report to a file.
- `--json`: Output report as JSON.
- `-r, --remote <uri-or-name>`: Remote SSH workspace URI or saved connection name for hash verification.
- `-c, --container <uri>`: Container workspace URI for hash verification.

### Output Content
- Executive goal and status.
- Agent event timeline.
- Files changed with before/after line counts.
- Test and linter results.
- Itemized token usage and cost calculation.
- Auto-generated PR description.

---

## 11. `devx usage`

Analyze token spend and USD pricing across sessions and individual runs.

```bash
devx usage [OPTIONS]
```

### Options
- `--session <id>`: Filter usage to a specific session.
- `--run <id>`: Filter usage to a specific run ID.
- `--markdown`: Render as an ASCII / Markdown usage receipt.
- `--json`: Output machine-readable usage records.

---

## 12. `devx audit`

Export a tamper-evident audit stream of all agent operations.

```bash
devx audit [OPTIONS]
```

### Options
- `--session <id>`: Restrict audit export to one session.
- `--format <json|jsonl>`: Output format (default: `json`).
- `--out <path>`: Write output to a file instead of stdout.
- `--verify`: Verify hash integrity of audited change entries.

---

## 13. `devx doctor`

Run comprehensive diagnostic checks on configuration, database integrity, and remote environments.

```bash
devx doctor [OPTIONS]
```

### Options
- `--remote <uri-or-name>`: Run an SSH preflight check (checks connectivity, auth, SFTP write permissions, git presence, and `.venv` status).
- `--ssh-key <path>`: SSH key for remote check.
- `--ssh-known-hosts <path>`: Known hosts file.
- `--accept-new-keys`: Auto-accept unseen host keys.
- `--json`: Output diagnostics as JSON.

---

## 14. `devx health`

Verify component health, database connectivity, and provider latencies.

```bash
devx health [OPTIONS]
```

### Options
- `--component <name>`: Filter check to `session_db`, `cache_db`, `workspace`, or `provider`.
- `--json`: Output health status as JSON.

---

## 15. `devx index`

Index codebase using local ONNX embeddings for semantic search.

```bash
devx index [OPTIONS]
```

### Options
- `--watch`: Run continuously in the background, re-indexing files on save.
- `--force`: Clear the semantic cache and re-index all project files from scratch.

---

## 16. `devx metrics`

Export operational metrics for monitoring and alerting.

```bash
devx metrics [OPTIONS]
```

### Options
- `--format <prometheus|json>`: Exposition format (default: `prometheus`).
- `--reset`: Reset metrics after exporting.

Exports counters for total agent runs, tool calls, failure counts, and Prometheus cumulative histograms for LLM request latency.

---

## 17. `devx lab`

Manage disposable, isolated Docker workspaces for safe agent execution.

```bash
devx lab up
devx lab down <CONTAINER_NAME>
```

- `devx lab up`: Boots a sandboxed container bound to `127.0.0.1` on a random port and prints ready-to-use `--remote` and `--container` connection commands.
- `devx lab down`: Stops and removes the disposable container.

---

## 18. `devx team`

Coordinate shared team workspaces using a local or network-mounted manifest (`.devx/team.json`).

```bash
# Initialize a team workspace
devx team init --name "Backend Engineering"

# View team workspace status and active members
devx team status

# Add a team member identifier
devx team add-member "alice@company.internal"

# Export team manifest
devx team export
```

---

## 19. `devx review`

Execute an automated multi-perspective code review with local static analysis pre-checks.

```bash
devx review [OPTIONS]
```

### Options
- `-s, --staged`: Review staged git changes only.
- `-b, --branch <name>`: Review changes between current branch and target branch (e.g. `main` or `origin/main`).
- `-c, --commit <hash>`: Review changes introduced in a specific git commit.
- `--save / --no-save`: Automatically persist review report to `.devx/reviews/` (Default: enabled).
- `--json`: Output report as machine-readable JSON.

### Examples
```bash
# Review current working tree diff
devx review

# Review staged changes
devx review --staged

# Review PR branch against main and emit JSON
devx review --branch main --json
```

---

## 20. `devx design`

Inspect repository topology, synthesize Mermaid architecture diagrams, create Architectural Decision Records (ADRs), or trace symbol call graphs.

```bash
devx design [OPTIONS]
```

### Options
- `-d, --diagram <kind>`: Synthesize Mermaid diagram: `flowchart` (default), `class`, or `sequence`.
- `-f, --focus <name>`: Focus diagram or analysis on a specific module or package name.
- `--adr <title>`: Create a new Architectural Decision Record in `.devx/design/ADR-XXXX-<title>.md`.
- `-e, --explore <symbol>`: Perform deep multi-hop research tracing definition, parameters, and all callers.

### Examples
```bash
# Generate architecture flowchart in Mermaid format
devx design --diagram flowchart

# Generate class hierarchy for specific module
devx design --diagram class --focus models

# Author a new ADR
devx design --adr "Adopt SQLite WAL Mode"

# Explore symbol references across files
devx design --explore "verify_token"
```

---

## 21. `devx test`

Run intelligent test selection, test flakiness and determinism probes, or integration tests.

```bash
devx test [ACTION] [TARGET] [OPTIONS]
```

### Arguments
- `ACTION`: Test action to run: `impact` (default), `flaky`, `unit`, `integration`.
- `TARGET`: Target test path, function name, or modified source file.

### Options
- `-r, --runs <n>`: Number of test execution passes for flaky check (Default: 3).

### Examples
```bash
# Find and run tests impacted by uncommitted git changes (TIA)
devx test impact

# Run tests impacted by a specific source file
devx test impact src/devx/rules.py

# Probe a test for flakiness across 5 runs with randomized seeds
devx test flaky tests/test_calc.py --runs 5

# Run integration tests
devx test integration
```

---

## 22. `devx ssh`

Manage saved SSH targets. Connections are stored in
`~/.devx/connections.json` (or the path configured by
`DEVX_CONNECTIONS_JSON`). A saved name can be used anywhere a command accepts
`--remote`.

```bash
devx ssh add prod server.example.com --user ubuntu --key ~/.ssh/id_ed25519 --path /srv/app
devx ssh test prod
devx ssh list
devx ssh remove prod
```

`ssh add` accepts `--port` (default `22`), `--user` (default `root`), `--path`
(remote workspace directory, default `.`), and `--key` (private-key path).
SSH host keys are verified against known-hosts settings. See
[Workspace Backends](05-workspace-backends.md) for URI formats, SSH config
aliases, authentication, and host-key behavior.

---

## 23. `devx remote`

Launch and manage detached agent sessions on an SSH host. Unlike
`devx ask --remote`, which runs the agent locally against a remote workspace,
`devx remote launch` starts the daemon on the remote host. Python 3 must be
available there.

```bash
devx remote launch --remote prod "Review the service and identify failing tests"
devx remote list --remote prod
devx remote attach SESSION_ID --remote prod
```

`launch` supports `--max-iterations` (default `8`). `--approve-all` lets the
detached agent approve its actions without interactive review; use it only for
a trusted, isolated host and workspace. Remote metadata, events, approvals,
and logs are written on the host under `~/.devx/remote_runs`; treat them as
sensitive.

---

## 24. `devx infra-diagnose`

Run guided, read-only host and service diagnostics over SSH. Supported hosts
are Ubuntu, Debian, and Amazon Linux with systemd. Each operation requires an
individual interactive approval; the CLI fails closed without a terminal.

```bash
devx infra-diagnose --remote prod
devx infra-diagnose --remote prod --include-configs
devx infra-diagnose --remote prod --fix
```

Checks cover host capacity, memory, load, failed units, networking and ports,
nginx, Docker, Gitea, Certbot, and an explicitly approved journal excerpt.
`--include-configs` offers additional individually approved configuration
reads. If a fixed check needs root privileges, devx first tries the SSH
account, then asks separately before retrying that exact operation with
noninteractive `sudo -n`; no sudo password is requested or stored. `--fix`
offers only an nginx reload after configuration validation passes, with
separate approval and a post-reload status check. It does not install or
upgrade packages, reboot, or change firewall settings.

---

## 25. `devx reset`

Remove devx configuration or generated state. Without a scope flag, `reset`
defaults to `--all`. It asks for confirmation unless `--force` or `--yes` is
provided. Review the scope carefully because reset removes data.

```bash
devx reset --project    # Remove project .devx configuration
devx reset --global     # Remove global config, credentials, sessions, and knowledge graph
devx reset --sessions   # Remove only saved session history
devx reset --cache      # Remove semantic cache and downloaded embedding models
devx reset --all        # Remove all supported devx state
```

Scopes are mutually exclusive. `--yes` assumes yes for prompts and is useful
for automation; `--force` also skips confirmation. Project reset removes only
the project's `.devx/` directory and preserves `.env`. Global reset removes
global credentials as well as global configuration and session state.

---

## Next Steps

- Learn how to interactively navigate `devx` in the [TUI Guide](04-tui-guide.md).
- Understand SSH, Container, and Lab workspaces in [Workspace Backends](05-workspace-backends.md).
- Learn about automated policy enforcement in [Governance and Safety](06-governance-and-safety.md).
