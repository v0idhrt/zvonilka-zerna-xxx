from __future__ import annotations

from pydantic import BaseModel


class ElevatorReserveRequest(BaseModel):
    supplier_name: str | None = None
    crop: str
    volume_tons: float | None = None
    slot_time: str
    simulate_conflict: bool = False
    simulate_slow_ms: int = 0
