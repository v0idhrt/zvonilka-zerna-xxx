from __future__ import annotations

from pathlib import Path

import httpx

from app.modules.campaigns.public import AGRO_ANNA_CAMPAIGN_ID, build_anna_agro_procurement_campaign
from app.modules.workspace.public import AGRO
from tests.modules.workspace.conftest import build_workspace_env, by_id


async def test_anna_agro_campaign_projection_and_roundtrip_preserves_both_managers(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    anna = build_anna_agro_procurement_campaign()
    anna.elevenlabs_agent_id = "agent_anna_live_1"
    env.campaigns.create_campaign(anna)
    anna_handlers = dict(anna.dialog_kb.objection_handlers)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        hyd = await client.post("/api/workspace/hydrate", json={"db": {}})
        assert hyd.status_code == 200
        db = hyd.json()["db"]

        alex_agent = by_id(db["agents"], "agent-yugagro")
        anna_agent = by_id(db["agents"], "agent-yugagro-anna")
        assert alex_agent["name"] == "Александр"
        assert anna_agent["name"] == "Анна"
        assert anna_agent["voiceId"] == "A33YfLcHpQ1Azi0qaIo4"
        assert anna_agent["gender"] == "female"
        assert anna_agent["filterPreset"] in {"low_quality_phone", "phone"}
        assert anna_agent["bgSound"] in {"office2", "office1"}

        # Saving workspace keeps Alexander and Anna completely independent and preserves Anna's 17 objection handlers
        saved = await client.put("/api/workspace", json={"db": db})
        assert saved.status_code == 200
        saved_anna = env.campaigns.get_campaign(AGRO_ANNA_CAMPAIGN_ID)
        saved_alex = env.campaigns.get_campaign(AGRO)

        assert saved_anna.elevenlabs_agent_id == "agent_anna_live_1"
        assert saved_anna.dialog_kb.voice_id == "A33YfLcHpQ1Azi0qaIo4"
        assert saved_anna.dialog_kb.agent_gender == "female"
        assert saved_anna.dialog_kb.objection_handlers == anna_handlers
        assert len(saved_anna.dialog_kb.objection_handlers) >= 15
        assert saved_alex.dialog_kb.agent_name == "Александр"
        assert saved_alex.dialog_kb.voice_id is None
