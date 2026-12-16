from __future__ import annotations


from devx.config import Settings
from devx.configuration import PROVIDERS, ConfigurationError, catalog_models, list_models


HELP_TOPICS = {
    "setup": (
        "SETUP\n"
        "/setup or /configure  Open provider, API key, base URL, and coding-model setup.\n"
        "/auth login openrouter Sign in to OpenRouter with OAuth PKCE.\n"
        "/auth status           Show active provider and auth status.\n"
        "/auth logout openrouter Remove stored OpenRouter API key.\n"
        "/config reset          Reset provider, model, and credentials back to defaults.\n"
        "/api-key set           Change only the masked API key."
    ),
    "auth": (
        "AUTH\n"
        "/auth login openrouter  Sign in to OpenRouter via browser OAuth PKCE.\n"
        "/login [openrouter]     Alias for /auth login.\n"
        "/auth status            Show active provider and masked key status.\n"
        "/auth logout openrouter Remove stored OpenRouter API key.\n"
        "CLI: devx auth login openrouter [--no-browser] [--timeout SEC]"
    ),
    "provider": (
        "PROVIDER\n"
        "/provider              List configured providers.\n"
        "/provider <number>     Select a listed provider.\n"
        "/provider use <name>   Select a provider by name.\n"
        "Use /setup when changing provider and model together."
    ),
    "model": (
        "MODEL\n"
        "/model                 Show curated coding models.\n"
        "/model <number>        Select a listed curated model.\n"
        "/model live             Discover models from the provider API.\n"
        "/model live tools      Show live tool-capable models.\n"
        "/model use <id>         Select a model by identifier."
    ),
    "session": (
        "SESSION\n"
        "/session                List saved sessions.\n"
        "/session use <id>       Switch and restore a saved session.\n"
        "/fork [name]            Fork current session into a new branch.\n"
        "/tree                   Visualize session hierarchy and active branch.\n"
        "/compact                Compact session context to bound tokens.\n"
        "/session rename <name>  Rename the current session.\n"
        "/session export <path>  Export the current session.\n"
        "/session import <path>  Import a session."
    ),
    "remote": (
        "REMOTE WORKSPACES AND DIAGNOSIS\n"
        "/remote connect <target>  Connect by saved SSH name or URI.\n"
        "/remote disconnect       Return to the local workspace.\n"
        "/remote sessions         List detached sessions on the SSH host.\n"
        "/remote launch <prompt>  Launch a detached agent session remotely.\n"
        "/remote attach <id>      Show events from a remote session.\n"
        "/infra-diagnose          Run individually approved Linux host checks.\n"
        "/infra-diagnose --include-configs  Also request approval for sensitive config reads.\n"
        "Connect first. Diagnosis supports Ubuntu, Debian, and Amazon Linux with systemd."
    ),
    "mode": (
        "MODE\n"
        "/mode                   Show active operational mode.\n"
        "/mode architect         Read-only exploration and planning mode.\n"
        "/mode code              Full implementation and test execution mode.\n"
        "/mode review            Diff review, testing, and security audit mode.\n"
        "/mode ask               Conversational Q&A mode without tool execution."
    ),
    "shortcuts": (
        "SHORTCUTS\n"
        "F1                     Show this help.\n"
        "Ctrl+L                 Clear the transcript.\n"
        "F2 / Ctrl+Shift+C      Copy the full transcript.\n"
        "Ctrl+Insert            Copy the full transcript.\n"
        "F3 / /copy last        Copy the latest agent response.\n"
        "Esc                     Cancel the active run.\n"
        "Ctrl+C                 Cancel; press twice quickly to request quit.\n"
        "Ctrl+Q / /exit         Request quit confirmation.\n"
        "Ctrl+V, Shift+Insert   Use normal terminal paste while input is focused.\n"
        "/paste                 Read the system clipboard into the input.\n"
        "/export <path>         Export the transcript as Markdown.\n"
        "Tab / Right Arrow       Accept an autocomplete suggestion.\n"
        "                         Tab moves focus normally when no suggestion is visible."
    ),
}


QUICK_START_HELP = (
    "QUICK START\n"
    "Describe a task in the prompt. Mention files with @path.\n"
    "First run: /setup    Change settings later: /setup\n"
    "\n"
    "COMMANDS\n"
        "/help [topic]         Show help or: setup, auth, provider, model, session, remote, mode, shortcuts.\n"
    "/setup                 Configure provider and coding model.\n/auth login openrouter Sign in to OpenRouter with OAuth PKCE.\n"
    "/provider              List or select a provider.\n"
    "/model                 Select a curated coding model.\n"
    "/session               List or switch saved sessions.\n"
    "/fork [name]           Fork session into a new branch.\n"
    "/tree                  Show session branch hierarchy.\n"
    "/compact               Compact transcript to save tokens.\n"
    "/mode [name]           Set mode: architect, code, review, ask.\n"
    "/agent [name]          Choose supervisor, planner, coder, or tester.\n"
    "/config show           Show active settings with the API key masked.\n"
    "/config reset          Reset configuration to defaults.\n"
    "/copy /copy last         Copy the full transcript or latest response.\n"
    "/paste /export <path>   Paste clipboard text or export Markdown transcript.\n"
    "/clear /diff             Clear the transcript or show the Git diff.\n"
    "/undo /plan <task>      Undo the last run or preview a plan.\n"
    "/review [focus]        Run multi-perspective review on uncommitted diff.\n"
    "/design [flow|class|seq] Synthesize Mermaid architecture diagram.\n"
    "/adr <title>           Create an Architectural Decision Record.\n"
    "/test [impact|flaky]   Run selective tests or probe flakiness.\n"
    "/remote connect TARGET Connect an SSH workspace; /help remote for remote sessions.\n"
    "/infra-diagnose        Diagnose a connected Linux host with per-check approval.\n"
    "/ssh                   Open saved SSH connection management.\n"
    "/sync [path]           Synchronize files with the connected SSH workspace.\n"
    "/cancel                 Cancel a running task.\n"
    "/exit                  Quit the TUI.\n"
    "\n"
    "Try /help session, /help mode, or /help shortcuts for details."
)


class HelpSystem:
    def __init__(self, app):
        self.app = app

    def show_help(self, topic: str = "") -> None:
        topic = topic.strip().lower()
        if topic in {"commands", "command", "all"}:
            topic = ""
        if topic:
            self.app._write(HELP_TOPICS.get(topic, f"No help topic: {topic}. Try /help."))
            return
        self.app._write(QUICK_START_HELP)


class ProviderManager:
    def __init__(self, app):
        self.app = app
        self._provider_choices: list[str] = []

    def show_providers(self) -> None:
        self._provider_choices = sorted(PROVIDERS)
        lines = ["Providers (use /provider <number> or /provider <name>):"]
        lines.extend(f"{index}. {name}" for index, name in enumerate(self._provider_choices, 1))
        self.app._write("\n".join(lines))

    def select_provider(self, value: str) -> None:
        value = value.strip()
        if value.isdigit():
            if not self._provider_choices:
                self._provider_choices = sorted(PROVIDERS)
            index = int(value)
            if not 0 < index <= len(self._provider_choices):
                self.app._write("Choose a provider number from the latest /provider list.")
                return
            value = self._provider_choices[index - 1]
        try:
            from devx.configuration import UserConfig
            UserConfig().set_provider(value)
            self.app.update_model_status()
            self.app._write(f"Provider saved: {value}. New runs will use it.")
        except ConfigurationError as exc:
            self.app._write(str(exc))

    def open_selector(self) -> None:
        """Open the provider and model selection popup widget."""
        from devx.config import Settings
        from devx.tui.components.modals import ProviderSelectionModal

        settings = Settings.load()
        selector = ProviderSelectionModal(settings, self._on_provider_selection_confirmed)
        self.app.push_screen(selector)

    def _on_provider_selection_confirmed(self, provider: str, model: str) -> None:
        """Handle confirmed provider/model selection from the modal.

        The modal already persisted the choice through ``apply_init`` (the
        shared ``devx init`` write path), so this only refreshes the UI.
        """
        self.app.update_model_status()
        self.app._write(f"Selected: {provider} / {model}. New runs will use it.")


class ModelManager:
    def __init__(self, app):
        self.app = app
        self._model_choices: list[str] = []

    def show_catalog(self, filter_text: str = "") -> None:
        settings = Settings.load()
        query = filter_text.strip().lower()
        models = catalog_models(settings.provider)
        if query:
            models = [item for item in models if query in item.identifier.lower()]
        self._model_choices = [item.identifier for item in models]
        if not self._model_choices:
            self.app._write(f"No curated coding models found for provider: {settings.provider}.")
            return
        lines = [
            (
                f"Curated coding models for {settings.provider} "
                "(use /model <number> or /model use <id>):"
            )
        ]
        lines.extend(
            f"{index}. {item.identifier}"
            + (" [free]" if item.free else "")
            + " [tools, coding]"
            for index, item in enumerate(models, 1)
        )
        self.app._write("\n".join(lines))

    def show_models(self, filter_text: str = "") -> None:
        settings = Settings.load()
        try:
            models = list_models(settings.base_url, settings.api_key)
        except ConfigurationError as exc:
            self.app._write(str(exc))
            return
        query = filter_text.strip().lower()
        if query == "free":
            models = [item for item in models if item.free]
        elif query == "tools":
            models = [item for item in models if item.tool_calling]
        elif query:
            models = [item for item in models if query in item.identifier.lower()]
        self._model_choices = [item.identifier for item in models[:50]]
        if not self._model_choices:
            self.app._write("No matching models returned by the active provider.")
            return
        heading = "Models (use /model <number> or /model use <id>)"
        if query:
            heading += f" — filter: {filter_text}"
        lines = [heading]
        lines.extend(
            f"{index}. {item.identifier}"
            + (" [free]" if item.free else "")
            + (" [tools]" if item.tool_calling else "")
            for index, item in enumerate(models[:50], 1)
        )
        self.app._write("\n".join(lines))

    def select_model(self, value: str) -> None:
        value = value.strip()
        if value.isdigit():
            index = int(value)
            if not 0 < index <= len(self._model_choices):
                self.app._write("Choose a model number from the latest /model list.")
                return
            value = self._model_choices[index - 1]
        if not value:
            self.app._write("Enter a model name or run /model first.")
            return
        try:
            from devx.configuration import UserConfig
            UserConfig().set_model(value)
            self.app.update_model_status()
            self.app._write(f"Model saved: {value}. New runs will use it.")
        except ConfigurationError as exc:
            self.app._write(str(exc))
