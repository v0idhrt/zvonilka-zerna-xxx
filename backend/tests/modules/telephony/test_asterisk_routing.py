from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI

from app.modules.telephony.public import (
    AsteriskHangupRequest,
    UnifiedDialRequest,
    UnifiedHangupRequest,
    router,
)
from tests.modules.telephony.asterisk_support import make_service


async def test_unified_routing_and_dial_contact(tmp_path: Path) -> None:
    ast_set, ast_calls, _, _, ast_seen = make_service(
        tmp_path / "ast_set", telephony_provider="asterisk"
    )
    campaign_a = ast_set.get_campaign("agro-procurement-default")
    assert ast_set.resolve_provider() == "asterisk"
    assert ast_set.resolve_provider("voximplant_ru") == "voximplant_ru"
    dial_ast = await ast_set.dial_unified(UnifiedDialRequest(to="+79187770001"), campaign_a)
    assert dial_ast["provider"] == "asterisk" and dial_ast["mode"] == "dry_run"
    dial_vox = await ast_set.dial_unified(
        UnifiedDialRequest(to="+79187770002", provider="voximplant_ru"), campaign_a
    )
    assert dial_vox["provider"] == "voximplant_ru" and dial_vox["mode"] == "dry_run"
    dc = await ast_set.dial_contact(
        campaign=campaign_a, to="8 918 777-00-03", caller_id=None, supplier_name=None,
        lead_source=None, attempt_id="att_dc1",
    )
    assert dc["provider"] == "asterisk" and dc["attempt_id"] == "att_dc1"
    ast_calls.create_call_session(campaign_a, phone="+79187770004", attempt_id="att_uh1")
    hang_ast = await ast_set.hangup_unified(UnifiedHangupRequest(call_id="att_uh1"))
    assert hang_ast["provider"] == "asterisk" and hang_ast["asterisk_response"]["mode"] == "dry_run"
    ast_calls.create_call_session(campaign_a, phone="+79187770005", attempt_id="att_uh2")
    hang_vox = await ast_set.hangup_unified(
        UnifiedHangupRequest(call_id="att_uh2", provider="voximplant_ru")
    )
    assert hang_vox["ok"] is True and "provider" not in hang_vox
    assert ast_seen == []

    by_campaign, _, _, _, _ = make_service(
        tmp_path / "by_campaign", campaign_provider="asterisk"
    )
    campaign_c = by_campaign.get_campaign("agro-procurement-default")
    assert by_campaign.resolve_provider(None, campaign_c) == "asterisk"
    dc_camp = await by_campaign.dial_contact(
        campaign=campaign_c, to="+79187770006", caller_id=None, supplier_name=None,
        lead_source=None, attempt_id="att_dc2",
    )
    assert dc_camp["provider"] == "asterisk" and dc_camp["mode"] == "dry_run"

    vox_svc, vox_calls, _, _, _ = make_service(tmp_path / "vox")
    campaign_v = vox_svc.get_campaign("agro-procurement-default")
    dial_explicit = await vox_svc.dial_unified(
        UnifiedDialRequest(to="+79187770007", provider="asterisk"), campaign_v
    )
    assert dial_explicit["provider"] == "asterisk"
    vox_calls.create_call_session(campaign_v, phone="+79187770008", attempt_id="att_vox_h")
    vox_hang = await vox_svc.hangup_unified(UnifiedHangupRequest(
        attempt_id="att_vox_h", provider="voximplant_ru"
    ))
    assert vox_hang["ok"] is True and vox_hang["tech_status"] == "rejected"
    vox_calls.create_call_session(campaign_v, phone="+79187770009", attempt_id="att_vox_h2")
    vox_hang2 = await vox_svc.hangup_asterisk(AsteriskHangupRequest(attempt_id="att_vox_h2"))
    assert vox_hang2["provider"] == "asterisk"


async def test_asterisk_router_endpoints(tmp_path: Path) -> None:
    service, _, _, _, _ = make_service(tmp_path, asterisk=True)
    app = FastAPI()
    app.state.container = SimpleNamespace(telephony=service)
    app.include_router(router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        conn = await client.post("/api/telephony/connect?provider=asterisk")
        assert conn.status_code == 200 and conn.json()["connected"] is True
        cids = await client.get("/api/telephony/caller-ids?provider=asterisk")
        assert cids.status_code == 200 and "+74951112233" in cids.json()["caller_ids"]
        eps = await client.get("/api/telephony/asterisk/endpoints")
        assert eps.status_code == 200 and len(eps.json()["endpoints"]) == 3
        dial = await client.post(
            "/api/telephony/asterisk/dial", json={"to": "+79187778899"}
        )
        assert dial.status_code == 200 and dial.json()["provider"] == "asterisk"
        assert dial.json()["mode"] == "live"
        attempt_id = dial.json()["attempt_id"]
        hang = await client.post(
            "/api/telephony/asterisk/hangup", json={"channel_id": f"ast-{attempt_id}"}
        )
        assert hang.status_code == 200 and hang.json()["ok"] is True
        unified = await client.post(
            "/api/telephony/dial",
            json={"to": "8 918 000 11 22", "provider": "asterisk"},
        )
        assert unified.status_code == 200 and unified.json()["provider"] == "asterisk"
        unified_id = unified.json()["attempt_id"]
        unified_hang = await client.post(
            "/api/telephony/hangup", json={"call_id": unified_id, "provider": "asterisk"}
        )
        assert unified_hang.status_code == 200 and unified_hang.json()["provider"] == "asterisk"
        wh_payload = {"event_id": "evt_r", "attempt_id": attempt_id, "event_type": "ringing"}
        wh = await client.post("/api/webhooks/asterisk/call-event", json=wh_payload)
        assert wh.status_code == 200 and wh.json()["deduplicated"] is False
        wh_dup = await client.post("/api/webhooks/asterisk/call-event", json=wh_payload)
        assert wh_dup.status_code == 200 and wh_dup.json()["deduplicated"] is True
