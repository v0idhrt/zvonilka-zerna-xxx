from __future__ import annotations

from pathlib import Path

import httpx

from app.kernel.outcomes import CallAxes
from app.kernel.settings import SettingsManager
from app.modules.calls.public import TranscriptTurn
from app.modules.contacts.public import ContactRecord
from app.modules.telephony.asterisk_adapter import AsteriskClient
from app.modules.telephony.public import (
    AsteriskCallEventRequest,
    AsteriskDialRequest,
    AsteriskHangupRequest,
)
from tests.modules.telephony.asterisk_support import make_service


async def test_asterisk_connect_endpoints_caller_ids_and_errors(tmp_path: Path) -> None:
    dry, _, _, _, seen = make_service(tmp_path / "dry")
    conn = await dry.connect("asterisk")
    assert conn["connected"] is False and conn["mode"] == "dry_run"
    assert conn["provider"] == "asterisk" and "dry-run" in conn["message"]
    eps = await dry.list_asterisk_endpoints()
    assert eps["configured"] is False and eps["endpoints"] == []
    cids = await dry.list_caller_ids("asterisk")
    assert cids["configured"] is False and cids["endpoints"] == []
    assert seen == []

    live, _, _, _, live_seen = make_service(tmp_path / "live", asterisk=True)
    live_conn = await live.connect(provider="asterisk")
    assert live_conn["connected"] is True and live_conn["mode"] == "live"
    assert live_conn["asterisk_version"] == "20.5.0"
    assert live_conn["system_name"] == "asterisk-1"
    assert live_conn["stasis_app"] == "zvonilka-ai"
    assert live_conn["message"].startswith("Подключено к Asterisk ARI")
    info_req = next(r for r in live_seen if r.url.path.endswith("/asterisk/info"))
    assert info_req.headers["authorization"].startswith("Basic ")
    live_eps = await live.list_asterisk_endpoints()
    assert live_eps["configured"] is True and len(live_eps["endpoints"]) == 3
    assert live_eps["endpoints"][0] == {
        "technology": "PJSIP", "resource": "100", "state": "online",
        "channel_ids": ["ch1"], "endpoint": "PJSIP/100",
    }
    live_cids = await live.list_caller_ids("asterisk")
    assert live_cids["default_caller_id"] == "+74951112233"
    assert "+74951112233" in live_cids["caller_ids"]
    assert "100" in live_cids["caller_ids"] and "+79181234567" in live_cids["caller_ids"]
    assert "trunk" not in live_cids["caller_ids"] and len(live_cids["endpoints"]) == 3

    def failing(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/asterisk/info"):
            return httpx.Response(503, json={"message": "unavailable"})
        raise httpx.ConnectError("ari down")

    broken, _, _, _, _ = make_service(tmp_path / "broken", asterisk=True, handler=failing)
    bad_conn = await broken.connect("asterisk")
    assert bad_conn["connected"] is False and bad_conn["mode"] == "live"
    assert "HTTP 503" in bad_conn["error"] and "Не удалось подключиться" in bad_conn["message"]
    bad_eps = await broken.list_asterisk_endpoints()
    assert bad_eps["configured"] is True and bad_eps["endpoints"] == []
    assert "ari down" in bad_eps["error"]


def test_endpoint_formatting_template_trunk_context_and_override(tmp_path: Path) -> None:
    settings = SettingsManager(env_path=tmp_path / ".env", load_process_env=False)
    client = AsteriskClient(settings)
    assert client.build_channel_endpoint(
        normalized_to="+79181234567", caller_id="+74951112233"
    ) == "Local/+79181234567@zvonilka-outbound"
    settings.settings.asterisk_sip_trunk = "gsm"
    assert client.build_channel_endpoint(
        normalized_to="+79181234567", caller_id="+74951112233"
    ) == "PJSIP/+79181234567@gsm"
    settings.settings.asterisk_endpoint_template = "PJSIP/{digits}@{trunk}"
    assert client.build_channel_endpoint(
        normalized_to="+79181234567", caller_id="+74951112233"
    ) == "PJSIP/79181234567@gsm"
    assert client.build_channel_endpoint(
        normalized_to="+79181234567", caller_id="+74951112233",
        endpoint_override="  PJSIP/100  ",
    ) == "PJSIP/100"
    settings.settings.asterisk_endpoint_template = ""
    settings.settings.asterisk_sip_trunk = ""
    settings.settings.asterisk_context = ""
    assert client.build_channel_endpoint(
        normalized_to="+79181234567", caller_id="+74951112233"
    ) == "PJSIP/+79181234567"


async def test_asterisk_dial_dry_run_live_payload_and_stop_list(tmp_path: Path) -> None:
    dry, dry_calls, dry_contacts, _, dry_seen = make_service(
        tmp_path / "dry", telephony_provider="asterisk"
    )
    campaign = dry.get_campaign("agro-procurement-default")
    res = await dry.dial_asterisk(
        AsteriskDialRequest(to="8 (918) 777-88-99", supplier_name="СПК «Заря»"), campaign
    )
    assert res["ok"] is True and res["mode"] == "dry_run" and res["provider"] == "asterisk"
    attempt_id = res["attempt_id"]
    assert res["channel_id"] == f"ast-{attempt_id}"
    assert res["endpoint"] == "Local/+79187778899@zvonilka-outbound"
    assert dry_calls.get_call(attempt_id) is not None and dry_seen == []
    payload = res["ari_originate_payload"]
    assert payload["channelId"] == f"ast-{attempt_id}"
    assert payload["callerId"] == "+74950000000"
    assert payload["app"] == "zvonilka-ai" and payload["timeout"] == 45
    assert payload["appArgs"] == f"{attempt_id},{campaign.id}"
    variables = payload["variables"]
    assert variables["ZVONILKA_ATTEMPT_ID"] == attempt_id
    assert variables["ZVONILKA_TO"] == "+79187778899"
    assert variables["ZVONILKA_SUPPLIER_NAME"] == "СПК «Заря»"
    assert variables["ZVONILKA_SILENCE_HANGUP_SECONDS"] == str(
        campaign.delivery.silence_hangup_seconds
    )
    assert variables["ZVONILKA_WEBHOOK_URL"].endswith("/api/webhooks/asterisk/call-event")
    assert variables["ZVONILKA_TOOL_PROXY_URL"].endswith("/api/tools/execute")
    assert all(isinstance(v, str) for v in variables.values())

    phone = "+79180002222"
    dry_contacts.save_contact(ContactRecord(
        id="cnt_ast", campaign_id=campaign.id, phone=phone, raw_phone=phone,
        created_at="2026-01-01T00:00:00Z",
    ))
    call = dry_calls.create_call_session(campaign, phone=phone, attempt_id="att_stop")
    call.completed_at = "2026-01-01T00:05:00Z"
    call.axes = CallAxes(
        tech_status="rejected", funnel_stage="Отказ", next_action="complete",
        refusal_status="refused_do_not_call",
    )
    dry_calls.save_call(call)
    refusal = dry_calls.upsert_refusal_from_call(call)
    assert refusal is not None
    blocked = await dry.dial_asterisk(AsteriskDialRequest(to="8 918 000-22-22"), campaign)
    assert blocked["ok"] is False and blocked["blocked_by_stop_list"] is True
    assert blocked["provider"] == "asterisk" and blocked["refusal_id"] == refusal.id
    allowed = await dry.dial_asterisk(
        AsteriskDialRequest(to=phone, allow_stop_list_override=True), campaign
    )
    assert allowed["ok"] is True and allowed["mode"] == "dry_run"

    live, _, _, _, seen = make_service(tmp_path / "live", asterisk=True)
    live_res = await live.dial_asterisk(
        AsteriskDialRequest(to="+79187778899", endpoint_override="PJSIP/100"), campaign
    )
    assert live_res["ok"] is True and live_res["mode"] == "live"
    assert live_res["endpoint"] == "PJSIP/100"
    assert live_res["asterisk_response"] == {"id": "ast-live", "name": "PJSIP/100"}
    post = next(r for r in seen if r.method == "POST" and r.url.path.endswith("/channels"))
    assert post.headers["authorization"].startswith("Basic ")
    assert str(post.url) == "http://ari.local:8088/ari/channels"
    assert b'"channelId"' in post.content


async def test_asterisk_hangup_live_404_dry_run_and_missing(tmp_path: Path) -> None:
    dry, calls, contacts, _, _ = make_service(tmp_path / "dry")
    campaign = dry.get_campaign("agro-procurement-default")
    phone = "+79181110001"
    contacts.save_contact(ContactRecord(
        id="cnt_h", campaign_id=campaign.id, phone=phone, raw_phone=phone,
        created_at="2026-01-01T00:00:00Z",
    ))
    calls.create_call_session(campaign, phone=phone, attempt_id="att_dry")
    dry_res = await dry.hangup_asterisk(AsteriskHangupRequest(attempt_id="att_dry"))
    assert dry_res["ok"] is True and dry_res["provider"] == "asterisk"
    assert dry_res["channel_id"] == "ast-att_dry"
    assert dry_res["asterisk_response"]["mode"] == "dry_run"
    dry_call = calls.get_call("att_dry")
    assert dry_call is not None and dry_call.axes.tech_status == "rejected"

    def hangup_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE" and request.url.path.endswith("/ast-att_gone"):
            return httpx.Response(404)
        if request.method == "DELETE":
            return httpx.Response(204)
        raise AssertionError(request.url.path)

    live, live_calls, _, _, live_seen = make_service(
        tmp_path / "live", asterisk=True, handler=hangup_handler
    )
    live_calls.create_call_session(campaign, phone="+79181110002", attempt_id="att_live")
    by_channel = await live.hangup_asterisk(AsteriskHangupRequest(channel_id="ast-att_live"))
    assert by_channel["ok"] is True and by_channel["attempt_id"] == "att_live"
    assert by_channel["channel_id"] == "ast-att_live"
    assert by_channel["asterisk_response"]["ok"] is True
    assert by_channel["asterisk_response"]["status_code"] == 204
    delete_req = next(r for r in live_seen if r.method == "DELETE")
    assert delete_req.url.params["reason"] == "operator_hangup"
    assert delete_req.url.path.endswith("/channels/ast-att_live")

    live_calls.create_call_session(campaign, phone="+79181110003", attempt_id="att_gone")
    gone = await live.hangup_asterisk(AsteriskHangupRequest(
        attempt_id="att_gone", channel_id="ast-att_gone", reason="normal",
    ))
    assert gone["ok"] is True and gone["asterisk_response"]["already_gone"] is True
    missing = await live.hangup_asterisk(AsteriskHangupRequest(call_id="nope"))
    assert missing["ok"] is False and missing["provider"] == "asterisk"
    assert "не найдена" in missing["error"]


async def test_asterisk_webhook_idempotency_and_silence_timeout(tmp_path: Path) -> None:
    service, calls, _, port, _ = make_service(tmp_path)
    campaign = service.get_campaign("agro-procurement-default")
    calls.create_call_session(
        campaign, phone="+79187776655", attempt_id="att_ast_wh", tech_status="answered"
    )
    event = AsteriskCallEventRequest(
        event_id="a_1", attempt_id="att_ast_wh", event_type="completed",
        channel_id="ast-att_ast_wh", cause=16, cause_txt="Normal Clearing",
        elevenlabs_conversation_id="conv_a",
        recording_url="https://example.test/a.mp3",
        transcript=[TranscriptTurn(role="user", text="Есть пшеница")],
    )
    first = await service.handle_asterisk_webhook_event(event)
    assert first["ok"] is True and first["deduplicated"] is False
    assert port.completed == [{
        "attempt_id": "att_ast_wh", "tech_status": "answered", "conversation_id": "conv_a",
        "recording_url": "https://example.test/a.mp3", "transcript_turns": 1,
    }]
    assert first["axes"]["funnel_stage"] == "Завершён"
    duplicate = await service.handle_asterisk_webhook_event(event)
    assert duplicate["ok"] is True and duplicate["deduplicated"] is True
    assert duplicate["axes"]["funnel_stage"] == "Завершён"
    assert len(port.completed) == 1
    assert service._idempotency.get_asterisk_event("att_ast_wh:a_1") is not None
    assert service._idempotency.get_voximplant_event("att_ast_wh:a_1") is None

    calls.create_call_session(
        campaign, phone="+79187776656", attempt_id="att_ast_to", tech_status="answered"
    )
    timeout = await service.handle_asterisk_webhook_event(AsteriskCallEventRequest(
        event_id="a_2", attempt_id="att_ast_to", event_type="silence_timeout",
        phone="+79187776656",
    ))
    assert timeout["deduplicated"] is False
    assert port.completed[-1]["attempt_id"] == "att_ast_to"
    assert port.completed[-1]["tech_status"] == "no_answer"
    assert timeout["axes"]["tech_status"] == "no_answer"

    calls.create_call_session(
        campaign, phone="+79187776658", attempt_id="att_ast_to_spoken", tech_status="answered"
    )
    spoken_timeout = await service.handle_asterisk_webhook_event(AsteriskCallEventRequest(
        event_id="a_2_spoken", attempt_id="att_ast_to_spoken", event_type="silence_timeout",
        phone="+79187776658",
        transcript=[{"role": "user", "text": "Семечка есть на продажу.", "timestamp_sec": 12.0}],
    ))
    assert spoken_timeout["deduplicated"] is False
    assert port.completed[-1]["attempt_id"] == "att_ast_to_spoken"
    assert port.completed[-1]["tech_status"] == "answered"
    assert spoken_timeout["axes"]["tech_status"] == "answered"

    calls.create_call_session(campaign, phone="+79187776657", attempt_id="att_ast_ring")
    ring = await service.handle_asterisk_webhook_event(AsteriskCallEventRequest(
        event_id="a_3", attempt_id="att_ast_ring", event_type="ringing",
    ))
    assert ring["deduplicated"] is False and ring["axes"]["tech_status"] == "ringing"


async def test_asterisk_dial_failure_marks_call_failed_and_completed(tmp_path: Path) -> None:
    def fail_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("All connection attempts failed", request=request)

    service, calls, _, _, _ = make_service(tmp_path / "exc", handler=fail_handler, asterisk=True)
    campaign = service.get_campaign("agro-procurement-default")
    try:
        res_exc = await service.dial_asterisk(
            AsteriskDialRequest(campaign_id=campaign.id, to="+79186316811", attempt_id="att_ast_fail_exc"),
            campaign,
        )
        assert res_exc["ok"] is False
    except Exception:
        pass
    failed_exc = calls.get_call("att_ast_fail_exc")
    assert failed_exc is not None
    assert failed_exc.axes.tech_status == "failed" and failed_exc.completed_at is not None

    def err_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"message": "Channel unavailable"})

    service_err, calls_err, _, _, _ = make_service(tmp_path / "err", handler=err_handler, asterisk=True)
    campaign_err = service_err.get_campaign("agro-procurement-default")
    res = await service_err.dial_asterisk(
        AsteriskDialRequest(campaign_id=campaign_err.id, to="+79186316811", attempt_id="att_ast_fail_err"),
        campaign_err,
    )
    assert res["ok"] is False
    failed_err = calls_err.get_call("att_ast_fail_err")
    assert failed_err is not None
    assert failed_err.axes.tech_status == "failed" and failed_err.completed_at is not None
