from __future__ import annotations

from typing import Any

from app.modules.calls.public import CallsService
from app.modules.campaigns.public import CampaignsService
from app.modules.export.contracts import REFUSAL_EXPORT_COLUMNS
from app.modules.export.domain.projections import (
    build_flat_offer_rows,
    build_funnel_summary,
    rows_to_csv_bytes,
)


class ExportService:
    """Read-only use-cases for funnel summary and CSV/JSON exports."""

    def __init__(self, campaigns: CampaignsService, calls: CallsService) -> None:
        self._campaigns = campaigns
        self._calls = calls

    def _offers_rows(
        self, campaign_id: str | None
    ) -> tuple[list[str], list[dict[str, Any]]]:
        return build_flat_offer_rows(
            self._calls.list_calls(campaign_id=campaign_id),
            self._campaigns.list_campaigns(),
            campaign_id=campaign_id,
        )

    def funnel_summary(self, campaign_id: str | None = None) -> dict[str, Any]:
        calls = self._calls.list_calls(campaign_id=campaign_id)
        campaigns = self._campaigns.list_campaigns()
        refusals = self._calls.list_refusals(campaign_id=campaign_id)
        return build_funnel_summary(calls, campaigns, refusals, campaign_id=campaign_id)

    def offers_csv(self, campaign_id: str | None = None) -> bytes:
        columns, rows = self._offers_rows(campaign_id)
        return rows_to_csv_bytes(columns, rows)

    def offers_payload(self, campaign_id: str | None = None) -> dict[str, Any]:
        columns, rows = self._offers_rows(campaign_id)
        return {
            "campaign_id": campaign_id,
            "columns": columns,
            "count": len(rows),
            "rows": rows,
        }

    def refusals_csv(self, campaign_id: str | None = None) -> bytes:
        refusals = self._calls.list_refusals(campaign_id=campaign_id)
        rows = [r.model_dump() for r in refusals]
        return rows_to_csv_bytes(list(REFUSAL_EXPORT_COLUMNS), rows)

    def refusals_payload(self, campaign_id: str | None = None) -> dict[str, Any]:
        refusals = self._calls.list_refusals(campaign_id=campaign_id)
        return {
            "campaign_id": campaign_id,
            "count": len(refusals),
            "refusals": [r.model_dump() for r in refusals],
        }
