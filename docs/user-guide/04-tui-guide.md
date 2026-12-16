# TUI Workflow Guide for `devx`

The `devx` Terminal User Interface (TUI) is a full-screen, keyboard-driven environment built with [Textual](https://textual.textualize.io/). It combines the velocity of conversational AI with the safety of inline diff reviews and deterministic undo operations.

---

## 1. Launching the TUI

Start the TUI from any project root:

```bash
# Launch interactive TUI in the current workspace
devx tui

# Or simply:
devx

# Or resume a specific saved session:
devx tui --session feature-auth
```

---

## 2. Interface Layout

The TUI is organized into four primary functional zones:

```
┌────────────────────────────────────────────────────────────────────────┐
│ [devx]  Provider: openrouter | Model: openrouter/free | Workspace: .   │ Top Bar
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│ > refactor the JWT validation middleware                               │
│                                                                        │
│ PLAN:                                                                  │
│ 1. Inspect @src/auth.py for header extraction logic.                  │ Main Transcript
│ 2. Add bearer token normalization and audience checks.                 │ (RichLog)
│ 3. Run pytest tests/test_auth.py to verify.                            │
│                                                                        │
│ [Approve Write: src/auth.py] (Modal Dialogue)                          │
│                                                                        │
├────────────────────────────────────────────────────────────────────────┤
│ Context: 12k / 200k tokens | ● copied full transcript (3 lines)(clip) │ Status Bar
├────────────────────────────────────────────────────────────────────────┤
│ > @src/auth.py _                                                       │ Input Prompt
└────────────────────────────────────────────────────────────────────────┘
```

1. **Top Bar**:
   - Active LLM Provider (`openai`, `openrouter`, `anthropic`, `gemini`/`google`, `ollama`, `baseten`).
   - Active Coding Model.
   - Workspace target (local directory or remote indicator `dev-box:/srv/app`).
   - Active Session ID.
2. **Main Transcript (`RichLog`)**:
   - Streaming markdown output and reasoning steps.
   - Syntax-highlighted code blocks.
   - Live test execution outputs and linter reports.
3. **Status Bar**:
   - Token consumption indicators.
   - Clipboard action notifications (e.g. `● copied full transcript (3 lines)(clip)`).
   - Execution state indicators (`Idle`, `Planning`, `Coding`, `Running Tests`).
4. **Input Prompt**:
   - Multi-line text input.
   - Intelligent popup autocomplete triggered by `@` (files) and `/` (slash commands).

---

## 3. Slash Commands Reference

Slash commands provide instant control over configuration, sessions, models, and system state.

### Configuration & Credentials

| Command | Description |
|---|---|
| `/setup` or `/configure` | Open the interactive provider, model, API key, and base URL setup modal |
| `/auth login openrouter` | Sign in to OpenRouter via OAuth PKCE (browser flow) |
| `/auth status` | Show active provider and masked auth status |
| `/auth logout openrouter` | Remove stored OpenRouter API key |
| `/config show` | Print active configuration settings with the API key safely masked |
| `/config reset` | Reset provider, model, and credentials back to built-in defaults |
| `/api-key set` | Open a masked modal dialogue to update only the provider API key |

### Provider & Model Management

| Command | Description |
|---|---|
| `/provider` | List registered providers (`openai`, `openrouter`, `anthropic`, `gemini`, `google`, `ollama`, `baseten`). Azure OpenAI is not currently supported by the runtime. |
| `/provider <number>` | Select a provider by list index |
| `/provider use <name>` | Select a provider directly by name (e.g. `/provider use anthropic`) |
| `/model` | Show curated, agent-ready coding models for the active provider |
| `/model <number>` | Select a curated model by list index |
| `/model live` | Query the provider endpoint live to discover all available models |
| `/model live tools` | Filter live models to those that explicitly report tool-calling support |
| `/model use <id>` | Select any model by identifier (e.g. `/model use claude-3-7-sonnet`) |

### Operational Modes

| Command | Description |
|---|---|
| `/mode` | Display active operational mode and description |
| `/mode code` | Full coding mode with file mutations, execution, and testing |
| `/mode architect` | System exploration and architectural planning mode (no write mutations) |
| `/mode review` | Code review and test verification mode without file writes |
| `/mode ask` | Conversational Q&A mode without mutating files |

### Client Intelligence & Testing

| Command | Description |
|---|---|
| `/review` | Run automated multi-perspective code review on current working tree diff |
| `/review <lens>` | Focus review on specific critic lens (`security`, `performance`, `correctness`) |
| `/design` | Synthesize Mermaid architecture flowchart of repository topology |
| `/design <kind>` | Generate specific diagram: `flowchart`, `class`, or `sequence` |
| `/adr <title>` | Author and persist an Architectural Decision Record in `.devx/design/` |
| `/test` | Run tests impacted by recent git changes (Test-Impact Analysis) |
| `/test flaky <path>` | Run test determinism probe (3 isolated runs with varied hash seeds) |
| `/sync [path]` | Synchronize files with the connected SSH workspace |

### Workflows & Execution Control

| Command | Description |
|---|---|
| `/plan <task>` | Formulate a detailed plan for `<task>` without executing file writes or commands |
| `/diff` | Display the current bounded Git diff of all uncommitted workspace changes |
| `/undo` | Roll back all approved file modifications from the previous agent run |
| `/cancel` | Cancel an active agent run immediately |
| `/copy` | Copy the entire transcript to the operating system clipboard |
| `/clear` | Clear the transcript screen (equivalent to `Ctrl+L`) |
| `/exit` | Gracefully disconnect remote backends and close the TUI |

### Session Management & Branching

| Command | Description |
|---|---|
| `/session` | List all saved sessions with creation dates and message counts |
| `/session use <id>` | Switch to and restore an existing session |
| `/fork [name]` | Fork the active conversation into a new experimental branch |
| `/tree` | Render an ASCII visual tree of the session branch hierarchy |
| `/compact` | Compact historical messages into a milestone summary to bound tokens |
| `/session rename <name>` | Assign a human-readable name to the current session |
| `/session export <path>` | Export current session data to a JSON file |
| `/session import <path>` | Import a session backup into the local session database |
| `/agent [name]` | Select a specialist agent such as `supervisor`, `planner`, `coder`, or `tester` |

### Remote Workspaces

| Command | Description |
|---|---|
| `/remote connect <uri-or-name>` | Connect to a remote SSH workspace — a saved connection name/ID or a bare URI (e.g. `dev-box:/srv/app`) |
| `/remote disconnect` | Disconnect remote SSH backend and return to the local workspace |
| `/remote sessions` | List detached agent sessions on the connected SSH host |
| `/remote launch <prompt>` | Start a detached agent session on the connected SSH host |
| `/remote attach <id>` | Display recent events from a detached remote session |
| `/ssh` or `/connections` | Open saved SSH connection management |
| `/infra-diagnose` | Run individually approved, read-only checks on a connected Ubuntu, Debian, or Amazon Linux host with systemd |
| `/infra-diagnose --include-configs` | Also request separate approval for sensitive service configuration reads |

`/remote launch` runs the agent daemon on the remote machine; ordinary TUI
tasks after `/remote connect` use the remote machine as a workspace. Diagnosis
prompts separately for each command and read. Use `/help remote` for these
commands in the TUI.

### Help

| Command | Description |
|---|---|
| `/help` | Show the Quick Start guide and command overview |
| `/help setup` | Display help for provider and configuration setup |
| `/help provider` | Display provider management help |
| `/help model` | Display model curation and discovery help |
| `/help session` | Display session management help |
| `/help shortcuts` | List all keyboard shortcuts and navigation bindings |
| `/help remote` | Explain SSH workspace, detached session, and infrastructure diagnosis commands |

---

## 4. Keyboard Shortcuts & Bindings

| Shortcut | Action | Details |
|---|---|---|
| **F1** | Open Help | Opens the comprehensive in-TUI help documentation |
| **Ctrl+C** *(single)* | Cancel Run | Cancels an active run; does nothing when idle (transcript copy is `F2`/`Ctrl+Shift+C`/`/copy`) |
| **Ctrl+C** *(twice)* | Safe Quit | Pressing `Ctrl+C` twice within 1.5 seconds opens a quit-confirmation dialog; confirming quits the application |
| **Ctrl+Q** | Quit | Opens the quit confirmation and cleans up the remote connection when exiting |
| **Ctrl+L** | Clear Transcript | Clears all scrollback text from the active transcript view |
| **F2** / **Ctrl+Insert** | Copy Transcript | Copies transcript to the system clipboard |
| **Right Arrow** / **Tab** | Accept Completion | Completes the selected suggestion in `@` or `/` autocomplete popups; Tab moves focus normally when none is visible |
| **Escape** | Dismiss Modal | Closes non-mandatory modal dialogs |

---

## 5. Modal Dialogs

`devx` uses modal dialogs to capture decisions and credentials without polluting the conversation transcript.

### 1. Provider Setup Modal (`/setup`)
- Select provider and model using clean dropdowns.
- Masked API key entry field.
- Custom base URL input for providers and compatible endpoints that use one. Azure OpenAI deployment and API-version handling are not implemented.
- Embeddings toggle switch.

### 2. Approval Modal
Whenever the agent proposes writing code or executing a command, execution pauses on the worker thread, and an approval modal is marshaled onto the Textual UI thread:
- **Header**: Action type (`write`, `replace`, `shell`) and target file/command.
- **Reason**: The agent's stated justification.
- **Diff Preview**: Bounded, syntax-highlighted unified diff showing exactly what lines will be added or removed.
- **Buttons**:
  - `Approve`: Applies the modification.
  - `Deny`: Refuses the action and returns a denial error to the agent to prompt an alternative strategy.
  - `Cancel Run`: Cancels the entire task execution.

### 3. Plan Preview Modal (`/plan`)
- Presents an implementation plan before any code is generated.
- Allows approving the plan to proceed with execution or rejecting it to re-prompt.

---

## 6. Clipboard Integration & Mechanisms

`devx` implements a multi-tiered clipboard architecture to ensure reliable copy operations across diverse environments:

```mermaid
graph TD
    COPY[Copy Action F2 / /copy] --> OS[1. OS-Native Utility]
    OS -->|Windows| CLIP[clip.exe]
    OS -->|macOS| PBCOPY[pbcopy]
    OS -->|Linux Wayland| WLCOPY[wl-copy]
    OS -->|Linux X11| XCLIP[xclip / xsel]
    
    OS -->|Utility Unavailable| OSC52[2. Textual Terminal OSC 52]
    OSC52 -->|Unsupported Terminal| TKINTER[3. Standard Tkinter Fallback]
```

1. **Native OS Utilities**:
   - Windows: `clip.exe`
   - macOS: `pbcopy`
   - Linux: `wl-copy` (Wayland), `xclip`, `xsel` (X11)
2. **Terminal OSC 52 Sequences**:
   - If no native CLI clipboard utility is installed (such as inside headless Docker containers or minimal SSH shells), `devx` emits standard ANSI OSC 52 escape sequences so your local terminal emulator captures the clipboard content.
3. **Tkinter Fallback**:
   - Standard library clipboard fallback if GUI bindings are available.

The status bar displays which mechanism succeeded:
`● copied full transcript (N lines)(clip)` or `● copied full transcript (N lines)(osc52)`.

---

## Next Steps

- Learn about remote servers and Docker containers in [Workspace Backends](05-workspace-backends.md).
- Understand how `devx` protects credentials and rollback history in [Governance and Safety](06-governance-and-safety.md).
- Explore local ONNX models and caching in [Token Optimization](07-token-optimization.md).
