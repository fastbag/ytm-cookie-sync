"""Setup for the optional, user-entered link to the existing HA login panel."""

from __future__ import annotations

from typing import TYPE_CHECKING

from music_assistant_models.config_entries import ConfigEntry
from music_assistant_models.enums import ConfigEntryType
from music_assistant.models.setup_flow import SetupFlowError

from .status import panel_url

if TYPE_CHECKING:
    from music_assistant.models.setup_flow import SetupSession

async def run_setup(session: SetupSession) -> None:
    """Collect no credentials; only an optional HTTPS panel URL."""
    value = session.context.setup_data.get("helper_panel_url", "")
    errors = None
    while True:
        submitted = await session.form(
            [ConfigEntry(key="helper_panel_url", type=ConfigEntryType.STRING, required=False, value=value)],
            step_id="user", errors=errors, last_step=True,
        )
        value = submitted.get("helper_panel_url", "")
        try:
            validated = panel_url(value)
        except ValueError:
            errors = {"helper_panel_url":"invalid_panel_url"}
            value = ""  # never echo credentials or URL query parameters in the form
            continue
        try:
            await session.finish({"helper_panel_url":validated})
            return
        except SetupFlowError as err:
            errors = {"base":err}
