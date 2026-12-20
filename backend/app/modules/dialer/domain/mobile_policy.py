from __future__ import annotations

from typing import Any

from app.modules.campaigns.public import CampaignConfig

MOBILE_PROVIDER = "asterisk_mobile"
DEFAULT_DEFERRED_REASON = "mobile_unavailable"


def is_mobile_campaign(campaign: CampaignConfig) -> bool:
    return campaign.delivery.provider == MOBILE_PROVIDER


def effective_concurrency(campaign: CampaignConfig, stored: int) -> int:
    if is_mobile_campaign(campaign):
        return 1
    return max(1, min(20, int(stored)))


def clamp_requested_concurrency(
    campaign: CampaignConfig | None,
    requested: int,
) -> int:
    value = max(1, min(20, int(requested)))
    if campaign is not None and is_mobile_campaign(campaign):
        return 1
    return value


def is_deferred_result(result: Any) -> bool:
    return (
        isinstance(result, dict)
        and bool(result.get("deferred"))
        and not bool(result.get("ok"))
    )


def deferred_reason(result: Any) -> str:
    reason = result.get("reason") if isinstance(result, dict) else None
    return str(reason) if reason else DEFAULT_DEFERRED_REASON


def deferred_message(result: Any) -> str:
    message = result.get("message") if isinstance(result, dict) else None
    return str(message) if message else ""
