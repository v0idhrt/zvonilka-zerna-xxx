from __future__ import annotations

import asyncio
from typing import Any

import httpx
from fastapi import HTTPException

from app.kernel.clock import utc_now_iso
from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallsService
from app.modules.campaigns.public import CampaignConfig, CampaignsService
from app.modules.contacts.public import ContactRecord, ContactsService
from app.modules.workspace.contracts import (
    WorkspaceDialerPort,
    WorkspaceTelephonyPort,
)
from app.modules.workspace.domain.campaign_compiler import (
    compile_campaign,
    resolve_delivery_provider,
)
from app.modules.workspace.domain.constants import (
    ACTIVE_STATUSES,
    ASTERISK_MOBILE_PROFILE,
    ASTERISK_PROFILE,
    DEFAULT_DIALER_STATE,
    INACTIVE_STATUSES,
    PROFILE,
    Row,
)
from app.modules.workspace.domain.contact_compiler import compile_contacts
from app.modules.workspace.domain.overlay import apply_backend_overlay
from app.modules.workspace.domain.primitives import (
    active_config,
    ensure_workspace_shape,
    index_rows,
)
from app.modules.workspace.repo import WorkspaceRepository

SavePlan = tuple[CampaignConfig, CampaignConfig | None, list[ContactRecord], str | None, int]


class WorkspaceService:
    """L5 BFF service synchronizing ui_workspace.json with campaigns, contacts, calls, telephony, and dialer."""

    def __init__(
        self,
        repo: WorkspaceRepository,
        settings_manager: SettingsManager,
        campaigns: CampaignsService,
        contacts: ContactsService,
        calls: CallsService,
        *,
        telephony_port: WorkspaceTelephonyPort | None = None,
        dialer_port: WorkspaceDialerPort | None = None,
    ) -> None:
        self._repo = repo
        self._settings_manager = settings_manager
        self._campaigns = campaigns
        self._contacts = contacts
        self._calls = calls
        self._telephony_port = telephony_port
        self._dialer_port = dialer_port
        self._lock = asyncio.Lock()

    def bind_telephony_port(self, port: WorkspaceTelephonyPort) -> None:
        self._telephony_port = port

    def bind_dialer_port(self, port: WorkspaceDialerPort) -> None:
        self._dialer_port = port

    def _get_dialer_state(self, campaign_id: str) -> Row:
        if self._dialer_port is not None:
            return dict(self._dialer_port.get_campaign_state(campaign_id))
        return dict(DEFAULT_DIALER_STATE)

    async def _telephony(self) -> tuple[list[Row], Row]:
        settings = self._settings_manager.settings
        health = self._settings_manager.get_health()
        campaigns = self._campaigns.list_campaigns()
        vox_default = settings.voximplant_caller_id or "+74950000000"
        asterisk_default = settings.asterisk_caller_id or "+74950000000"
        if self._telephony_port is not None:
            caller_ids = list((await self._telephony_port.list_caller_ids()).get("caller_ids", []))
        else:
            caller_ids = [vox_default]
            for camp in campaigns:
                if camp.delivery.caller_id and camp.delivery.caller_id not in caller_ids:
                    caller_ids.append(camp.delivery.caller_id)
        asterisk_numbers: list[str] = []
        for camp in campaigns:
            number = camp.delivery.caller_id
            if (
                camp.delivery.provider == ASTERISK_PROFILE
                and number
                and number != asterisk_default
                and number not in asterisk_numbers
            ):
                asterisk_numbers.append(number)
        vox_profile = {
            "id": PROFILE, "provider": "Voximplant RU (ОАТС)", "type": "API", "status": "Подключён",
            "name": vox_default, "numbers": ",".join(n for n in caller_ids if n != vox_default), "lines": "10",
            "mode": "live" if health.voximplant_configured and settings.voximplant_rule_id else "dry_run",
        }
        asterisk_profile = {
            "id": ASTERISK_PROFILE, "provider": "Asterisk (Своя АТС / SIP)", "type": "SIP",
            "status": "Подключён", "name": asterisk_default, "host": settings.asterisk_ari_url or "",
            "numbers": ",".join(asterisk_numbers), "lines": "10",
            "mode": "live" if health.asterisk_configured else "dry_run",
        }
        mobile_profile = {
            "id": ASTERISK_MOBILE_PROFILE, "provider": "Asterisk (Bluetooth-телефон)",
            "type": "Bluetooth", "status": "Не подключён", "name": "Мой телефон",
            "numbers": "", "lines": "1", "mode": "dry_run",
        }
        meta = {
            "elevenlabs_configured": health.elevenlabs_configured,
            "voximplant_configured": health.voximplant_configured,
            "asterisk_configured": health.asterisk_configured,
            "telephony_provider": health.telephony_provider,
        }
        return [vox_profile, asterisk_profile, mobile_profile], meta

    def _build_overlay(self, db: Row, profiles: list[Row], meta: Row) -> Row:
        campaigns = self._campaigns.list_campaigns()
        contacts = self._contacts.list_contacts()
        calls = self._calls.list_calls()
        refusals = self._calls.list_refusals()
        campaign_ids = {camp.id for camp in campaigns} | {call.campaign_id for call in calls}
        dialer_states = {cid: self._get_dialer_state(cid) for cid in campaign_ids}
        settings = self._settings_manager.settings
        return apply_backend_overlay(
            db, profiles, meta, campaigns=campaigns, contacts=contacts, calls=calls, refusals=refusals,
            dialer_states=dialer_states, default_voice_id=settings.elevenlabs_voice_id,
            default_tts_speed=settings.elevenlabs_tts_speed, now_iso=utc_now_iso(),
        )

    def _build_save_plans(self, db: Row, baseline: Row | None) -> list[SavePlan]:
        voice = db["voice"]
        versions = index_rows(voice["versions"])
        existing_campaigns = {camp.id: camp for camp in self._campaigns.list_campaigns()}
        settings = self._settings_manager.settings
        now_iso = utc_now_iso()
        plans: list[SavePlan] = []
        for row in db["campaigns"]:
            c, version = active_config(db, row, versions)
            status = row.get("status")
            previous = existing_campaigns.get(row["id"])
            if not c or (status == "Черновик" and not version and previous is None):
                continue
            c = {**c, "id": row["id"], "name": c.get("name") or row["name"]}
            provider = resolve_delivery_provider(c, previous)
            mobile = provider == ASTERISK_MOBILE_PROFILE
            default_caller_id = (
                ""
                if mobile
                else (settings.asterisk_caller_id or settings.voximplant_caller_id)
                if provider == ASTERISK_PROFILE
                else settings.voximplant_caller_id
            )
            camp = compile_campaign(
                c, version, db, previous, baseline,
                default_caller_id=default_caller_id,
                default_voice_id=settings.elevenlabs_voice_id,
                default_tts_speed=settings.elevenlabs_tts_speed,
            )
            compiled_contacts = compile_contacts(
                camp, c, db, self._contacts.list_contacts(camp.id), voice["refusals"], now_iso=now_iso,
            )
            concurrency = 1 if mobile else int(c.get("parallel") or 1)
            plans.append((camp, previous, compiled_contacts, status, concurrency))
        return plans

    def _apply_save_plans(self, plans: list[SavePlan]) -> None:
        for camp, previous, compiled_contacts, status, concurrency in plans:
            if camp != previous:
                self._campaigns.create_campaign(camp)
            if compiled_contacts:
                self._contacts.save_contacts_batch(compiled_contacts)
            if status not in ACTIVE_STATUSES | INACTIVE_STATUSES:
                continue
            mobile = camp.delivery.provider == ASTERISK_MOBILE_PROFILE
            state = self._get_dialer_state(camp.id)
            if mobile:
                switched = previous is None or previous.delivery.provider != ASTERISK_MOBILE_PROFILE
                enabled = (
                    status in ACTIVE_STATUSES
                    and not switched
                    and bool(state["enabled"])
                )
                concurrency = 1
            else:
                enabled = status in ACTIVE_STATUSES
            target_concurrency = max(1, min(20, concurrency))
            if (
                enabled != state["enabled"]
                or state["concurrency"] != target_concurrency
            ) and self._dialer_port is not None:
                self._dialer_port.set_campaign_enabled(camp.id, enabled, concurrency=concurrency)

    def _sync_checked_refusals(self, refusal_rows: list[Row]) -> None:
        checked = {r["id"] for r in refusal_rows if r.get("checked")}
        for refusal in self._calls.list_refusals():
            if refusal.id in checked and refusal.review_status == "pending":
                self._calls.update_refusal_review(refusal.id, "confirmed_stop")

    async def _sync_active_campaigns(self, plans: list[SavePlan]) -> list[str]:
        sync_errors: list[str] = []
        for camp, _, _, status, _ in plans:
            if status in ACTIVE_STATUSES:
                try:
                    await self._campaigns.sync_agent(camp.id)
                except (HTTPException, httpx.HTTPError, RuntimeError, ValueError):
                    sync_errors.append(camp.id)
        return sync_errors

    async def read_workspace(self, seed: dict[str, Any] | None = None) -> dict[str, Any]:
        async with self._lock:
            retained = self._repo.load()
            profiles, meta = await self._telephony()
            if retained is None and seed is None:
                overlay = self._build_overlay({}, profiles, meta)
                return {
                    "ok": True,
                    "initialized": False,
                    "db": None,
                    "overlay": overlay,
                    "backend_campaigns": overlay["campaigns"],
                    "meta": meta,
                }
            base = retained if retained is not None else seed
            assert base is not None
            merged = self._build_overlay(base, profiles, meta)
            if seed is not None:
                self._repo.save(merged)
            return {"ok": True, "initialized": True, "db": merged, "meta": meta}

    async def write_workspace(
        self,
        db: dict[str, Any],
        sync_elevenlabs: bool = False,
    ) -> dict[str, Any]:
        async with self._lock:
            baseline = self._repo.load()
            ensure_workspace_shape(db)
            plans = self._build_save_plans(db, baseline)
            self._apply_save_plans(plans)
            self._sync_checked_refusals(db["voice"]["refusals"])
            profiles, meta = await self._telephony()
            merged = self._build_overlay(db, profiles, meta)
            self._repo.save(merged)
            sync_errors = await self._sync_active_campaigns(plans) if sync_elevenlabs else []
            return {
                "ok": True,
                "initialized": True,
                "db": merged,
                "meta": meta,
                **({"sync_errors": sync_errors} if sync_errors else {}),
            }
