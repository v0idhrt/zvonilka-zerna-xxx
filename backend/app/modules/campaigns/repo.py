from __future__ import annotations

from app.kernel.json_store import JsonCollection, JsonStore
from app.modules.campaigns.contracts import CampaignConfig
from app.modules.campaigns.domain.seed_agro import build_agro_procurement_campaign

AGRO_DEFAULT_CAMPAIGN_ID = "agro-procurement-default"


class CampaignRepository:
    """Typed repository owning campaigns.json with live object identity."""

    def __init__(self, store: JsonStore) -> None:
        self._store = store
        self._collection: JsonCollection[CampaignConfig] = JsonCollection(
            store,
            "campaigns.json",
            CampaignConfig,
            key_field="id",
        )
        if not self._collection.contains(AGRO_DEFAULT_CAMPAIGN_ID):
            self._collection.save(build_agro_procurement_campaign())

    def list_all(self) -> list[CampaignConfig]:
        return self._collection.values()

    def get(self, campaign_id: str) -> CampaignConfig | None:
        return self._collection.get(campaign_id)

    def save(self, campaign: CampaignConfig) -> CampaignConfig:
        return self._collection.save(campaign)

    def delete(self, campaign_id: str) -> bool:
        return self._collection.delete(campaign_id)

    def invalidate_all_synced_agents(self) -> int:
        """Clears ElevenLabs agent bindings on every campaign after credentials rotation."""
        changed = 0
        with self._collection.lock:
            for campaign in self._collection.values():
                if campaign.elevenlabs_agent_id is None and campaign.last_synced_at is None:
                    continue
                campaign.elevenlabs_agent_id = None
                campaign.last_synced_at = None
                changed += 1
            if changed:
                self._collection.persist()
        return changed
