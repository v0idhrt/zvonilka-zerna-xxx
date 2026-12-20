from __future__ import annotations

from typing import Any
from uuid import uuid4

import httpx

from app.kernel.clock import utc_now_iso
from app.kernel.settings import SettingsManager
from app.kernel.settings_models import RuntimeSettings
from app.modules.campaigns.public import CampaignRepository
from app.modules.messaging.channels.email_sender import deliver_email
from app.modules.messaging.channels.telegram_sender import PyrogramSender, deliver_telegram
from app.modules.messaging.channels.whatsapp_sender import deliver_whatsapp
from app.modules.messaging.contracts import (
    FollowupMessageRecord, MessengerAccountProfile, MessengerAccountProfilePublic,
    MessengerAccountProfileUpsert, SendFollowupRequest,
)
from app.modules.messaging.domain.credentials import (
    compute_channels_status, resolve_effective_messaging_creds, to_public_messaging_profile,
)
from app.modules.messaging.repo import MessagingRepository
from app.modules.speech.public import normalize_spoken_recipient

_DEFAULT_SUBJECT = "Закупка сельхозпродукции — «ЮгАгро»"
_SECRET_FIELDS = frozenset({
    "telegram_session_string", "telegram_api_hash", "telegram_bot_token",
    "telegram_gateway_token", "whatsapp_api_token", "smtp_password",
})


class MessagingService:
    """Use-cases for omnichannel follow-up delivery, outbox retry, and messenger profiles."""

    def __init__(
        self,
        repo: MessagingRepository,
        campaigns_repo: CampaignRepository,
        settings_manager: SettingsManager,
        *,
        pyrogram_sender: PyrogramSender | None = None,
    ) -> None:
        self._repo = repo
        self._campaigns_repo = campaigns_repo
        self._settings_manager = settings_manager
        self._pyrogram_sender = pyrogram_sender

    def _make_http_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=15.0)

    def get_status(self) -> dict[str, Any]:
        return compute_channels_status(
            self._settings_manager.settings,
            self._repo.list_messaging_profiles(),
            self._repo.list_messages(),
        )

    def list_profiles(self) -> list[MessengerAccountProfilePublic]:
        return [to_public_messaging_profile(p) for p in self._repo.list_messaging_profiles()]

    def upsert_profile(
        self, req: MessengerAccountProfileUpsert, profile_id: str | None = None,
    ) -> MessengerAccountProfilePublic:
        pid = (profile_id or req.id or f"mprof_{uuid4().hex[:8]}").strip()
        existing = self._repo.get_messaging_profile(pid)
        now_iso = utc_now_iso()
        data = existing.model_dump() if existing else {"id": pid, "created_at": now_iso}
        updates = req.model_dump(exclude_none=True)
        updates.pop("id", None)
        for key, value in updates.items():
            if isinstance(value, str):
                value = value.strip()
            if existing and value == "" and key in _SECRET_FIELDS:
                continue
            data[key] = value
        data["id"] = pid
        data["updated_at"] = now_iso
        if not data.get("created_at"):
            data["created_at"] = now_iso
        prof = MessengerAccountProfile.model_validate(data)
        return to_public_messaging_profile(self._repo.save_messaging_profile(prof))

    def delete_profile(self, profile_id: str) -> bool:
        return self._repo.delete_messaging_profile(profile_id)

    def list_messages(
        self, campaign_id: str | None = None, attempt_id: str | None = None,
    ) -> list[FollowupMessageRecord]:
        return self._repo.list_messages(campaign_id=campaign_id, attempt_id=attempt_id)

    def _resolve_effective_creds(
        self, campaign_id: str | None, explicit_profile_id: str | None,
    ) -> tuple[RuntimeSettings, str | None]:
        base = self._settings_manager.settings.model_copy()
        prof: MessengerAccountProfile | None = None
        if explicit_profile_id:
            prof = self._repo.get_messaging_profile(explicit_profile_id)
        if prof is None and campaign_id:
            camp = self._campaigns_repo.get(campaign_id)
            if camp is not None:
                pid = camp.delivery.messaging_profile_id or camp.dialog_kb.messaging_profile_id
                if pid:
                    prof = self._repo.get_messaging_profile(pid)
                if prof is None and camp.elevenlabs_agent_id:
                    prof = self._repo.get_messaging_profile_for_agent(camp.elevenlabs_agent_id)
        return resolve_effective_messaging_creds(base, prof)

    async def _dispatch_delivery(
        self,
        req: SendFollowupRequest,
        normalized: str,
        subject: str,
        creds: RuntimeSettings,
        client: httpx.AsyncClient,
    ) -> tuple[str, str, str | None, str | None]:
        if req.channel == "email":
            return await deliver_email(normalized, subject, req.message, client, creds)
        if req.channel == "whatsapp":
            try:
                return await deliver_whatsapp(
                    normalized, req.message, req.attempt_id, req.campaign_id, client, creds,
                )
            except Exception as exc:
                return "failed", creds.whatsapp_provider or "whatsapp", None, str(exc)
        if req.channel == "telegram":
            try:
                return await deliver_telegram(
                    normalized, req.message, req.attempt_id, req.campaign_id, client, creds,
                    pyrogram_sender=self._pyrogram_sender,
                )
            except Exception as exc:
                return "failed", "telegram", None, str(exc)
        return "queued_no_credentials", "outbox_queue", None, None

    async def send_followup(
        self,
        req: SendFollowupRequest,
        *,
        idempotency_key: str | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> FollowupMessageRecord:
        """Validates, normalizes, and sends (or queues into Outbox) a Telegram, WhatsApp, or Email message."""
        normalized, norm_err = normalize_spoken_recipient(
            req.channel, req.recipient, fallback_call_phone=req.fallback_phone,
        )
        if norm_err or not normalized:
            raise ValueError(norm_err or "Некорректный адрес получателя")

        creds, resolved_profile_id = self._resolve_effective_creds(
            req.campaign_id, req.messaging_profile_id,
        )
        subject = (req.subject or _DEFAULT_SUBJECT).strip()
        owns_client = http_client is None
        client = http_client or self._make_http_client()
        try:
            status, provider, provider_mid, err_msg = await self._dispatch_delivery(
                req, normalized, subject, creds, client,
            )
        finally:
            if owns_client:
                await client.aclose()

        now_iso = utc_now_iso()
        record = FollowupMessageRecord(
            id=f"msg_{uuid4().hex[:10]}",
            attempt_id=req.attempt_id,
            campaign_id=req.campaign_id,
            messaging_profile_id=resolved_profile_id,
            channel=req.channel,
            raw_recipient=req.recipient,
            normalized_recipient=normalized,
            subject=subject if req.channel == "email" else None,
            message=req.message,
            status=status,  # type: ignore[arg-type]
            provider=provider,
            provider_message_id=provider_mid,
            error=err_msg,
            idempotency_key=idempotency_key,
            created_at=now_iso,
            sent_at=now_iso if status == "sent" else None,
        )
        self._repo.save_message(record)
        return record

    async def retry_message(
        self, message_id: str, *, http_client: httpx.AsyncClient | None = None,
    ) -> FollowupMessageRecord:
        """Re-attempts delivery of a queued or failed outbox message after credentials are connected."""
        existing = self._repo.get_message(message_id)
        if existing is None:
            raise KeyError(f"Сообщение {message_id} не найдено")

        fresh = await self.send_followup(
            SendFollowupRequest(
                campaign_id=existing.campaign_id,
                attempt_id=existing.attempt_id,
                messaging_profile_id=existing.messaging_profile_id,
                channel=existing.channel,
                recipient=existing.normalized_recipient,
                subject=existing.subject,
                message=existing.message,
            ),
            idempotency_key=existing.idempotency_key,
            http_client=http_client,
        )
        self._repo.delete_message(fresh.id)
        existing.status = fresh.status
        existing.provider = fresh.provider
        existing.provider_message_id = fresh.provider_message_id
        existing.error = fresh.error
        existing.sent_at = fresh.sent_at
        self._repo.save_message(existing)
        return existing
