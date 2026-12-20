from __future__ import annotations

from collections.abc import Awaitable, Callable

from app.modules.calls.public import CallRecord, CallsService
from app.modules.campaigns.public import CampaignConfig
from app.modules.tools.public import ToolsService

from ..contracts import CallCompleteRequest, CallSimulateRequest
from . import scenarios


async def simulate_call_scenario(
    req: CallSimulateRequest,
    campaign: CampaignConfig,
    calls: CallsService,
    tools: ToolsService,
    complete_call: Callable[[CallRecord, CampaignConfig, CallCompleteRequest], Awaitable[CallRecord]],
) -> CallRecord:
    match req.scenario:
        case "agro_multi_item_correction":
            call, transcript = await scenarios.agro_multi_item_correction(campaign, calls, tools)
        case "slot_conflict_409":
            call, transcript = await scenarios.slot_conflict_409(campaign, calls, tools)
        case "refusal_do_not_call":
            call, transcript = scenarios.refusal_do_not_call(campaign, calls)
        case "callback_evening":
            call, transcript = scenarios.callback_evening(campaign, calls)

    return await complete_call(call, campaign, CallCompleteRequest(tech_status="answered", transcript=transcript))
