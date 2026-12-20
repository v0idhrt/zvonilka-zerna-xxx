from __future__ import annotations

from collections.abc import Awaitable, Callable

from app.kernel.http import HttpClientFactory
from app.modules.calls.public import CallRecord
from app.modules.campaigns.public import CampaignConfig

WebhookDispatcher = Callable[[CallRecord, CampaignConfig, HttpClientFactory], Awaitable[str | None]]


async def dispatch_post_call_webhook(
    call: CallRecord,
    campaign: CampaignConfig,
    http_factory: HttpClientFactory,
) -> str | None:
    webhook_url = (campaign.delivery.post_call_webhook_url or "").strip()
    if not webhook_url:
        return None
    try:
        async with http_factory.create_client(webhook_url, timeout=5.0) as client:
            response = await client.post(
                webhook_url,
                headers={
                    "Content-Type": "application/json",
                    "X-Attempt-Id": call.attempt_id,
                    "X-Campaign-Id": campaign.id,
                },
                json=call.model_dump(),
            )
        return f"http_{response.status_code}"
    except Exception as exc:
        return f"error:{type(exc).__name__}"
