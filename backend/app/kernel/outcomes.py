from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

TechStatusType = Literal[
    "queued",
    "dialing",
    "ringing",
    "answered",
    "busy",
    "no_answer",
    "rejected",
    "failed",
]

NextActionType = Literal[
    "complete",
    "retry",
    "callback_evening",
    "schedule_date",
    "manager_review",
]

RefusalStatusType = Literal[
    "active",
    "refused_non_target",
    "refused_do_not_call",
]


class CallAxes(BaseModel):
    tech_status: TechStatusType = "queued"
    funnel_stage: str = ""
    next_action: NextActionType = "complete"
    refusal_status: RefusalStatusType = "active"
