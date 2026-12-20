from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI

from app.kernel.json_store import JsonStore
from app.kernel.settings import SettingsManager
from app.modules.campaigns.public import CampaignRepository
from app.modules.messaging.public import (
    MessagingRepository, MessagingService, SendFollowupRequest, router,
)


def _make_app(tmp_path: Path) -> tuple[FastAPI, MessagingService, MessagingRepository, Path]:
    store = JsonStore(tmp_path / "rt")
    repo = MessagingRepository(store)
    settings_manager = SettingsManager(env_path=tmp_path / ".env", load_process_env=False)
    service = MessagingService(repo, CampaignRepository(store), settings_manager)
    app = FastAPI()
    app.state.container = SimpleNamespace(messaging=service)
    app.include_router(router)
    return app, service, repo, tmp_path / "rt"


def _client(app: FastAPI) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


async def test_status_and_profile_crud_masks_secrets(tmp_path: Path) -> None:
    app, _service, repo, runtime_dir = _make_app(tmp_path)
    secrets = ("pyrogram_dummy_session_v2", "123456:bot-secret", "wa-secret-token", "re_secret_password")
    async with _client(app) as client:
        status_res = await client.get("/api/messaging/status")
        assert status_res.status_code == 200
        status = status_res.json()
        assert (status["profiles_count"], status["profiles"]) == (0, [])
        assert status["stats"] == {"total": 0, "sent": 0, "queued": 0, "failed": 0}
        assert [status[c]["configured"] for c in ("telegram", "whatsapp", "email")] == [False] * 3
        assert status["telegram"]["mode"] == "outbox_queue"

        created = await client.post("/api/messaging/profiles", json={
            "name": "Менеджер 2 — Персональный ТГ", "agent_id": "agent_manager_2",
            "telegram_session_string": "pyrogram_dummy_session_v2",
            "telegram_bot_token": "123456:bot-secret",
            "whatsapp_provider": "green_api", "whatsapp_instance_id": "7103000111",
            "whatsapp_api_token": "wa-secret-token",
            "smtp_host": "smtp.resend.com", "smtp_port": 465,
            "smtp_user": "noreply@example.com", "smtp_password": "re_secret_password",
            "smtp_from_email": "noreply@example.com",
        })
        assert created.status_code == 200
        profile = created.json()
        profile_id = profile["id"]
        assert profile_id.startswith("mprof_")
        assert (profile["name"], profile["agent_id"]) == ("Менеджер 2 — Персональный ТГ", "agent_manager_2")
        assert (profile["telegram_configured"], profile["telegram_mode"]) == (True, "pyrogram_mtproto")
        assert (profile["whatsapp_configured"], profile["email_configured"]) == (True, True)
        assert profile["smtp_from_email"] == "noreply@example.com"
        serialized = json.dumps(profile, ensure_ascii=False)
        for secret in secrets:
            assert secret not in serialized
        assert "telegram_session_string" not in profile and "smtp_password" not in profile

        listing = await client.get("/api/messaging/profiles")
        assert listing.status_code == 200
        assert [item["id"] for item in listing.json()] == [profile_id]

        updated = await client.put(f"/api/messaging/profiles/{profile_id}", json={
            "name": "Менеджер 2 — Обновлён", "telegram_session_string": "",
            "telegram_bot_token": "", "smtp_password": "",
        })
        assert updated.status_code == 200
        updated_body = updated.json()
        assert updated_body["name"] == "Менеджер 2 — Обновлён"
        assert updated_body["telegram_mode"] == "pyrogram_mtproto"
        assert (updated_body["email_configured"], updated_body["whatsapp_configured"]) == (True, True)
        stored = repo.get_messaging_profile(profile_id)
        assert stored is not None
        assert stored.telegram_session_string == "pyrogram_dummy_session_v2"
        assert stored.telegram_bot_token == "123456:bot-secret"
        assert stored.smtp_password == "re_secret_password"

        deleted = await client.delete(f"/api/messaging/profiles/{profile_id}")
        assert deleted.status_code == 200
        assert deleted.json() == {"ok": True, "deleted_profile_id": profile_id}
        assert repo.get_messaging_profile(profile_id) is None
        missing = await client.delete(f"/api/messaging/profiles/{profile_id}")
        assert missing.status_code == 404
        assert missing.json()["detail"] == f"Профиль мессенджеров '{profile_id}' не найден"
    assert json.loads((runtime_dir / "messaging_profiles.json").read_text("utf-8")) == []


async def test_send_normalizes_spoken_recipients_and_queues_without_credentials(
    tmp_path: Path,
) -> None:
    app, _service, _repo, runtime_dir = _make_app(tmp_path)
    async with _client(app) as client:
        wa = await client.post("/api/messaging/send", json={
            "channel": "whatsapp",
            "recipient": "восемь девятьсот восемнадцать сто двадцать три сорок пять шестьдесят семь",
            "message": "Пришлите объём и цену",
        })
        assert wa.status_code == 200
        wa_body = wa.json()
        assert wa_body["normalized_recipient"] == "+79181234567"
        assert (wa_body["status"], wa_body["provider"], wa_body["sent_at"]) == (
            "queued_no_credentials", "outbox_queue", None,
        )
        assert wa_body["id"].startswith("msg_")

        email = await client.post("/api/messaging/send", json={
            "channel": "email", "recipient": "агро дефис юг собака яндекс точка ру",
            "subject": "КП на закупку", "message": "Добрый день",
        })
        assert email.status_code == 200
        email_body = email.json()
        assert email_body["normalized_recipient"] == "agro-yug@yandex.ru"
        assert email_body["subject"] == "КП на закупку"
        assert email_body["status"] == "queued_no_credentials"

        tg = await client.post("/api/messaging/send", json={
            "channel": "telegram", "recipient": "собака ivanov нижнее подчёркивание agro",
            "message": "Здравствуйте",
        })
        assert tg.status_code == 200
        assert tg.json()["normalized_recipient"] == "@ivanov_agro"
        assert tg.json()["subject"] is None

        fallback = await client.post("/api/messaging/send", json={
            "channel": "whatsapp", "recipient": "на этот же номер",
            "fallback_phone": "+79189998877", "message": "Повтор на тот же номер",
        })
        assert fallback.status_code == 200
        assert fallback.json()["normalized_recipient"] == "+79189998877"

        bad = await client.post("/api/messaging/send", json={
            "channel": "whatsapp", "recipient": "не телефон", "message": "x",
        })
        assert bad.status_code == 400
        assert bad.json()["detail"].startswith("Не удалось распознать")
        messages = await client.get("/api/messaging/messages")
        assert messages.status_code == 200 and len(messages.json()) == 4
        missing_retry = await client.post("/api/messaging/retry/msg_missing")
        assert missing_retry.status_code == 404
        assert "msg_missing" in missing_retry.json()["detail"]
    assert len(json.loads((runtime_dir / "messages.json").read_text("utf-8"))) == 4


async def test_live_mock_delivery_retry_and_pyrogram(tmp_path: Path, monkeypatch) -> None:
    app, service, repo, _runtime_dir = _make_app(tmp_path)
    async with _client(app) as client:
        queued = await client.post("/api/messaging/send", json={
            "channel": "whatsapp", "recipient": "+79181234567",
            "attempt_id": "att-1", "message": "Добрый день. Отдел закупок ЮгАгро.",
        })
        assert queued.status_code == 200
        queued_id = queued.json()["id"]
        assert queued.json()["status"] == "queued_no_credentials"

    settings = service._settings_manager.settings
    settings.whatsapp_provider = "green_api"
    settings.whatsapp_instance_id = "7103000111"
    settings.whatsapp_api_token = "wa-token-secret"
    seen_urls: list[str] = []

    def wa_handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert "waInstance7103000111/sendMessage/wa-token-secret" in str(request.url)
        return httpx.Response(200, json={"idMessage": "BAE5F4A2001"})

    monkeypatch.setattr(
        service, "_make_http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(wa_handler)),
    )
    async with _client(app) as client:
        retried = await client.post(f"/api/messaging/retry/{queued_id}")
        assert retried.status_code == 200
        retried_body = retried.json()
        assert retried_body["id"] == queued_id
        assert (retried_body["status"], retried_body["provider"]) == ("sent", "green_api")
        assert retried_body["provider_message_id"] == "BAE5F4A2001"
        assert len(repo.list_messages()) == 1 and seen_urls

        settings.smtp_host = "smtp.resend.com"
        settings.smtp_user = "noreply@example.com"
        settings.smtp_password = "re_secret_password"
        settings.smtp_from_email = "noreply@example.com"
        resend_seen: dict[str, object] = {}

        def resend_handler(request: httpx.Request) -> httpx.Response:
            assert "api.resend.com/emails" in str(request.url)
            resend_seen["auth"] = request.headers.get("authorization")
            resend_seen["payload"] = json.loads(request.content)
            return httpx.Response(200, json={"id": "re_msg_1"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(resend_handler)) as mock_http:
            email_rec = await service.send_followup(
                SendFollowupRequest(
                    channel="email", recipient="agro-yug@yandex.ru",
                    subject="КП", message="Текст письма",
                ),
                http_client=mock_http, idempotency_key="idem-1",
            )
        assert (email_rec.status, email_rec.provider) == ("sent", "resend_api")
        assert (email_rec.provider_message_id, email_rec.idempotency_key) == ("re_msg_1", "idem-1")
        assert resend_seen["auth"] == "Bearer re_secret_password"

        before_tg = len(repo.list_messages())
        prof = (await client.post("/api/messaging/profiles", json={
            "name": "Менеджер TG", "agent_id": "agent_manager_2",
            "telegram_session_string": "pyrogram_dummy_session_v2",
        })).json()
        captured: list[tuple[str, str, str]] = []

        async def fake_pyrogram(
            session_string: str, recipient: str, message: str,
            api_id: str = "", api_hash: str = "", contact_label: str = "Поставщик",
        ) -> tuple[str, str, str | None, str | None]:
            captured.append((session_string, recipient, message))
            return "sent", "pyrogram_mtproto", "tg-777", None

        monkeypatch.setattr(service, "_pyrogram_sender", fake_pyrogram)
        tg = await client.post("/api/messaging/send", json={
            "messaging_profile_id": prof["id"], "channel": "telegram",
            "recipient": "восемь девятьсот восемнадцать двести двадцать два тридцать три сорок четыре",
            "message": "Здравствуйте, персональный менеджер",
        })
        assert tg.status_code == 200
        tg_body = tg.json()
        assert (tg_body["status"], tg_body["provider"]) == ("sent", "pyrogram_mtproto")
        assert tg_body["provider_message_id"] == "tg-777"
        assert tg_body["messaging_profile_id"] == prof["id"]
        assert captured == [(
            "pyrogram_dummy_session_v2", "+79182223344", "Здравствуйте, персональный менеджер",
        )]
        assert len(repo.list_messages()) == before_tg + 1
