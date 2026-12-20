from __future__ import annotations

from typing import Any

from app.kernel.events import CredentialsRotated, EventBus
from app.kernel.settings import SettingsManager
from app.kernel.settings_models import CredentialsUpdateRequest, HealthResponse
from app.modules.campaigns.public import CampaignRepository
from app.modules.voice.public import VoiceService


class SystemService:
    """L5 service for healthcheck and credentials management with rotation invalidation."""

    def __init__(
        self,
        settings_manager: SettingsManager,
        campaigns_repo: CampaignRepository,
        events: EventBus,
        voice: VoiceService | None = None,
    ) -> None:
        self._settings_manager = settings_manager
        self._campaigns_repo = campaigns_repo
        self._events = events
        self._voice = voice

    def get_health(self) -> HealthResponse:
        return self._settings_manager.get_health()

    def get_public_credentials(self) -> dict[str, Any]:
        return self._settings_manager.get_public_credentials()

    def apply_credentials_update(self, payload: CredentialsUpdateRequest) -> HealthResponse:
        previous_key = self._settings_manager.settings.elevenlabs_api_key
        self._settings_manager.update_credentials(payload)
        new_key = self._settings_manager.settings.elevenlabs_api_key
        if payload.elevenlabs_api_key and new_key and new_key != previous_key:
            self._campaigns_repo.invalidate_all_synced_agents()
            if self._voice is not None:
                self._voice.reset_caches()
            self._events.credentials_rotated.emit(
                CredentialsRotated(elevenlabs_key_changed=True)
            )
        return self._settings_manager.get_health()

    def put_system_credentials(self, payload: CredentialsUpdateRequest) -> dict[str, Any]:
        health = self.apply_credentials_update(payload)
        return {"ok": True, **health.model_dump()}
