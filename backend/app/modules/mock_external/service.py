from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

from app.kernel.clock import Clock, SystemClock
from app.modules.mock_external.contracts import ElevatorReserveRequest
from app.modules.mock_external.domain.catalog import (
    DEFAULT_SLOTS,
    PREBOOKED_SLOT,
    lookup_crop_quotation,
)


class MockExternalService:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock: Clock = clock or SystemClock()
        self._reserved_slots: dict[str, dict[str, Any]] = {}
        self._idempotency_store: dict[str, tuple[int, dict[str, Any]]] = {}
        self.reset()

    def reset(self) -> None:
        self._reserved_slots = {
            PREBOOKED_SLOT: {
                "slot_time": PREBOOKED_SLOT,
                "supplier_name": "Другой поставщик",
                "status": "reserved",
            }
        }
        self._idempotency_store = {}

    async def get_quotations(self, crop: str, simulate_slow_ms: int = 0) -> dict[str, Any]:
        if simulate_slow_ms > 0:
            await asyncio.sleep(simulate_slow_ms / 1000.0)
        matched = lookup_crop_quotation(crop)
        matched["updated_at"] = self._clock.now_iso()
        return matched

    def _available_slots(self) -> list[str]:
        return [slot for slot in DEFAULT_SLOTS if slot not in self._reserved_slots]

    def _conflict_body(self, clean_slot: str) -> dict[str, Any]:
        return {
            "error": f"Слот {clean_slot} уже занят другим поставщиком",
            "requested_slot": clean_slot,
            "available_slots": self._available_slots(),
        }

    def reserve_slot(
        self,
        req: ElevatorReserveRequest,
        idempotency_key: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        if idempotency_key and idempotency_key in self._idempotency_store:
            cached_status, cached_body = self._idempotency_store[idempotency_key]
            replay_body = dict(cached_body)
            replay_body["idempotent_replay"] = True
            return cached_status, replay_body

        clean_slot = req.slot_time.strip()
        if clean_slot in self._reserved_slots or req.simulate_conflict:
            conflict_body = self._conflict_body(clean_slot)
            if idempotency_key:
                self._idempotency_store[idempotency_key] = (409, conflict_body)
            return 409, conflict_body

        booking_id = f"BK-{uuid4().hex[:6].upper()}"
        ok_body: dict[str, Any] = {
            "booking_id": booking_id,
            "status": "confirmed",
            "confirmed_slot": clean_slot,
            "supplier_name": req.supplier_name or "Поставщик",
            "crop": req.crop,
            "volume_tons": req.volume_tons,
            "elevator": "Элеватор «Южный Колос» (ст. Павловская, ул. Элеваторная, 14)",
            "idempotency_key": idempotency_key,
            "idempotent_replay": False,
        }
        self._reserved_slots[clean_slot] = {
            "slot_time": clean_slot,
            "booking_id": booking_id,
            "supplier_name": ok_body["supplier_name"],
            "crop": req.crop,
            "status": "confirmed",
        }
        if idempotency_key:
            self._idempotency_store[idempotency_key] = (200, ok_body)
        return 200, ok_body
