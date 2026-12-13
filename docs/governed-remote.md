# Governed remote execution

`devx` can run the coding agent **where the code lives** — over SSH or inside a
container — while keeping the same governance it applies locally: per-action
approvals, a change journal with hash-guarded undo, and a portable audit trail.
Your model and your keys stay on your side of the connection; code never has to
leave your infrastructure.

This document covers the supported remote targets, the safety guarantees, the
governance controls, and how to verify a setup before you trust it.

## Why

- **Code stays put.** The agent reads and edits the repository on the remote
  host or in the container. Nothing is copied to a third party.
- **Bring your own model.** Providers are configured independently of the
  workspace, so an on-prem or self-hosted model is a first-class option.
- **Reversible by construction.** Every write is journaled with a before/after
  hash; `/undo` and `devx changes reject` refuse to clobber a file that changed
  since the run.
- **Auditable.** `devx audit export` emits a single portable stream of
  sessions, events, file changes, dead-lettered work, and token usage.

## Remote targets

### SSH (`ssh://`)

```bash
devx doctor --remote deploy@bastion:/srv/app
devx ask "fix the failing test" --remote deploy@bastion:/srv/app
devx doctor --remote prod   # saved connection name (see Saved SSH connections below)
devx ask "fix the failing test" --remote prod
```

URI forms accepted by `SshConfig.from_uri`:

| Form | Example |
| --- | --- |
| `user@host:/path` | `deploy@prod:/srv/app` |
| `ssh://user:password@host:port/path` | `ssh://deploy:s3cret@prod:2222/srv/app` |

#### Saved SSH connections

Instead of typing a bare URI every time, you can save a connection with `devx ssh add` and reference it by name or ID:

```bash
devx ssh add prod --host prod.example.com --user deploy --port 22 --path /srv/app --key ~/.ssh/id_ed25519
devx doctor --remote prod
devx ask "fix the failing test" --remote prod
```

Saved connections are stored in `~/.devx/connections.json` (overridable via `DEVX_CONNECTIONS_JSON`). Manage them with:

| Command | Purpose |
| --- | --- |
| `devx ssh add <name> --host <host> --user <user> [...]` | Save a new connection |
| `devx ssh list` | List all saved connections |
| `devx ssh test <name>` | Test connectivity and measure latency |
| `devx ssh remove <name>` | Delete a saved connection |

A saved connection keeps its own stored auth/host-key settings (`key_filename`, `known_hosts`, `allow_unknown_host_keys`). When you connect by name, global fallbacks (`DEVX_SSH_KEY`, `DEVX_SSH_KNOWN_HOSTS`, `DEVX_SSH_ALLOW_UNKNOWN_KEYS`) are applied only to fields the saved connection left unset.

Details not in the URI are resolved from `~/.ssh/config` (host, user, port,
`IdentityFile`, `ProxyCommand`) and from the environment. An explicit URI port
(`ssh://host:49153/path`) always wins over a `Port` stanza in the config:

| Variable / setting | Purpose |
| --- | --- |
| `DEVX_REMOTE_SSH` | Default remote target — a saved connection name/ID or a URI when `--remote` is not passed |
| `DEVX_SSH_KEY` | Private key path (`ask --ssh-key` overrides per run) |
| `DEVX_SSH_KNOWN_HOSTS` | Path to an SSH `known_hosts` file used for host-key verification |
| `DEVX_SSH_ALLOW_UNKNOWN_KEYS` | Opt-in: auto-add a new host key on first connect (throwaway targets only) |
| `.devx/config.json` `remote_ssh`, `ssh_key_path` | Project-level defaults |

#### Host-key verification

`devx` refuses to connect to a host whose key it does not recognize
(`RejectPolicy` — an unknown or silently-rekeyed host fails fast instead of
being auto-trusted, closing the man-in-the-middle window). Set
`DEVX_SSH_KNOWN_HOSTS` (or `ssh_known_hosts` in `.devx/config.json`) to the
`known_hosts` file you already trust, and hosts listed there connect normally
while everything else is refused.

The only exception is an explicit opt-in: `DEVX_SSH_ALLOW_UNKNOWN_KEYS=1` or the
`--accept-new-keys` flag on `devx ask` / `devx doctor` auto-adds a *new* host key
on first connect. This is for throwaway targets only — `devx lab` containers
(which get a fresh key on every boot) and CI ephemeral servers. `devx lab up`
prints the `--accept-new-keys` one-liner for exactly this reason.

### Containers (`container://` / `docker://`)

```bash
devx ask "run the suite" --container container://api-box/app
```

| Form | Meaning |
| --- | --- |
| `container://<name>/<path>` | Run in container `<name>`, workspace `<path>` |
| `container://<name>` | Workspace defaults to the container's working directory |
| `docker://<name>/<path>` | Alias for the same backend |

File operations use the container's shell (`docker exec`); no bind mount is
required, so the container's own filesystem view is authoritative. Set
`DEVX_CONTAINER` or `container` in `.devx/config.json` to make it the default.

## Safety guarantees

1. **Workspace sandbox.** All paths are resolved against the remote root; any
   path that escapes it raises immediately. Escape detection uses real path
   boundaries, so a sibling directory that merely shares a string prefix (for
   example `/srv/app2` vs a root of `/srv/app`) is rejected — a compromised
   model prompt cannot reach `/etc/passwd` or a neighbor deployment.
2. **Process-group cancellation.** SSH commands run under `setsid sh -c '…'`,
   and the process-group id is captured. Cancelling a run
   or hitting the timeout sends `SIGTERM` to the whole group, so background
   children (`&`, test runners, servers started by the command) die with it —
   closing the channel is not enough. In containers, where the `docker exec`
   client and the exec'd process are separate, the command records its own
   pid (`echo $$ > /tmp/devx-cgid-…`) and cancel/timeout issues a second
   `docker exec` that signals that pid — killing the CLI client alone would
   leave the command running inside the container.
3. **Hash-guarded undo.** Each write records `before_hash` and `after_hash`.
   Undo restores a file only if its current hash still matches what the run
   produced; otherwise it reports a conflict and leaves the file alone.
4. **Fail closed.** Connection loss is surfaced as a clear `ConnectionError`
   and the session is invalidated, never silently retried against a different
   host.
5. **Verified host keys.** Unknown or rekeyed hosts are refused by default
   (`RejectPolicy`); only a `known_hosts` file you point at
   (`DEVX_SSH_KNOWN_HOSTS`) or an explicit `--accept-new-keys` /
   `DEVX_SSH_ALLOW_UNKNOWN_KEYS` opt-in for throwaway targets permits a first
   connection. Auto-trust is never the silent default.
6. **Full-size undo backups.** Write backups are read without a size cap, so a
   pre-existing file *larger* than the read limit is still backed up in full and
   `devx changes reject` restores it byte-for-byte instead of truncating it.

## Connection health and recovery

- A dropped transport is detected before each operation and transparently
  re-established (with exponential backoff, three attempts).
- TCP keepalive is enabled on the transport to survive NAT and idle firewalls.
- `SshWorkspaceBackend.health_check()` runs a trivial remote command and
  reconnects once on failure; it returns a boolean and never raises.
- `devx doctor --remote <uri>` preflights connection, authentication, the
  workspace path, writability, `git`, and the virtualenv before you start.

## Governance controls

### Approvals

Remote runs use exactly the same approval path as local runs: file writes and
shell commands prompt before executing, and `--approve-all`, `--approval-cache`,
and `--approval-matching` behave identically.

### Policy presets

Presets are named bundles of hard constraints. Select one with
`DEVX_POLICY_PRESET` or `policy_preset` in `.devx/config.json`.

| Preset | Effect |
| --- | --- |
| `default` | Prompt for edits and shell commands on the selected workspace |
| `remote_only` | Refuse to execute shell commands on the local machine |
| `deny_local_writes` | Refuse to modify the local filesystem |
| `protected` | Always require approval for writes to sensitive files (`.env*`, keys, secrets) |
| `strict` | Remote execution only, no local writes (recommended for governed remote runs) |

```bash
DEVX_POLICY_PRESET=strict devx ask "refactor the parser" --remote deploy@prod:/srv/app
```

The constraints are enforced in `WorkspaceTools`: a local command under
`remote_only`, or a local write under `deny_local_writes`, raises before the
tool runs — regardless of whether the action was otherwise approved.

### File-by-file accept / reject

Every applied write is recorded in the change journal. Review and selectively
revert them:

```bash
devx changes list
devx changes list --run 4f2a1c --json
devx changes accept src/parser.py --run 4f2a1c   # keep
devx changes reject src/legacy.py --run 4f2a1c   # hash-guarded revert
```

`reject` reuses the same backend (`--remote` / `--container`) as the run, so it
reverts the file where the change was made. The journal stores each change's
backend-relative path (in addition to the local display path), so `reject` and
`devx verify --remote`/`--container` resolve a file to the correct spot on the
remote/container root instead of guessing from a recorded absolute path. If the
file changed since the run, `reject` exits non-zero and leaves it untouched.

### Audit trail

```bash
devx audit export --format jsonl --out audit.jsonl
devx audit export --session my-session --format json
```

The export contains sessions, agent events, journal changes, the dead-letter
queue, and per-model token usage in one stream.

## Cost visibility

Remote runs record token usage, which `devx usage` turns into dollars using a
per-model pricing table:

```bash
devx usage
devx usage --session my-session --json
devx usage --run 4f2a1c --markdown   # single-run cost receipt
```

Usage is captured automatically from every model call (planning, agent
streaming), and `--run` receipts aggregate per run regardless of which key the
run's rows landed under (session id, session name, or anonymous), so a run's
cost is always summed correctly.

Models without a known price are listed as *unpriced* rather than estimated.

## Verifying a deployment

1. `devx doctor --remote <uri-or-name> --json` — connection, auth, path, write access,
   git, virtualenv.
2. `DEVX_POLICY_PRESET=strict devx ask "<small task>" --remote <uri-or-name>` — observe
   the approval prompts and the resulting change journal.
3. `devx changes list` then `devx changes reject <path>` — confirm a single-file
   revert works and is hash-guarded.
4. `devx audit export --out audit.jsonl` — confirm the run is fully recorded.

## Limitations

- SSH and container targets are supported; orchestrator/Kubernetes backends are
  on the roadmap, not in this release.
- Connection multiplexing (ControlMaster-style reuse across processes) is not
  yet implemented; a single `SshWorkspaceBackend` reuses one connection for the
  life of a run.
- Policy presets are local to each checkout today; team-wide policy
  distribution is planned.
- **Sandboxing is lexical on remote/container targets.** Escape detection
  resolves path boundaries locally on the client, but there is no remote
  `readlink` traversal: a **symlink inside the workspace root that points
  outside it** would be followed by SFTP / `docker exec` on the far side. Keep
  untrusted remote or container workspaces free of absolute symlinks. (The
  local backend resolves symlinks itself and rejects those escaping the root.)
