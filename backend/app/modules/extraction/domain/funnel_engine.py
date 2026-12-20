from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.kernel.outcomes import CallAxes, NextActionType, RefusalStatusType, TechStatusType
from app.modules.calls.contracts import ProvenanceEntry, TranscriptTurn
from app.modules.campaigns.contracts import CampaignConfig

from .callbacks import CallbackSignals, detect_callback_signals
from .funnel_rules import evaluate_single_rule
from .patterns import (
    _DO_NOT_CALL_PATTERNS,
    _EVENING_CALLBACK_PATTERNS,
    _NON_TARGET_PATTERNS,
    _NO_STOCK_PATTERNS,
)
from .provenance import transcript_source


def pick_stage(campaign: CampaignConfig, preferred: str, fallback_idx: int = 0) -> str:
    stages = campaign.funnel_rules.stages
    if preferred in stages:
        return preferred
    pref_low = preferred.lower()
    for s in stages:
        if pref_low in s.lower() or s.lower() in pref_low:
            return s
    if stages:
        return stages[min(fallback_idx, len(stages) - 1)]
    return preferred


@dataclass
class FunnelOutcome:
    axes: CallAxes
    refusal_reason: str | None = None
    callback_scheduled_at: str | None = None


def classify_outcome(
    campaign: CampaignConfig,
    tech_status: TechStatusType,
    transcript: list[TranscriptTurn],
    extracted_fields: dict[str, Any],
    items: list[dict[str, Any]],
    provenance: dict[str, ProvenanceEntry],
    callback_crop: str | None,
) -> FunnelOutcome:
    user_turns = [turn for turn in transcript if turn.role == "user"]
    user_text = " \n ".join(turn.text for turn in user_turns)
    outcome = _classify_refusal(campaign, tech_status, user_turns, bool(items))
    if outcome is not None:
        return outcome
    outcome = FunnelOutcome(CallAxes(
        tech_status=tech_status,
        funnel_stage=pick_stage(campaign, "Целевой без товара"),
    ))

    signals = detect_callback_signals(user_turns)
    if items:
        outcome.axes.funnel_stage = pick_stage(campaign, "Есть товар — узнаём цены")
    elif signals.inbound_promise or signals.outbound_future or signals.outbound_evening:
        _apply_callback(
            outcome, campaign, signals, user_turns, user_text, extracted_fields, provenance, callback_crop,
        )
    elif signals.unsafe_driving or _is_intermediary(user_text):
        _set_route(outcome, campaign, "Требует проверки", "manager_review")
    elif not any(p.search(user_text) for p in _NO_STOCK_PATTERNS):
        agent_clarifications = sum(
            1
            for turn in transcript
            if turn.role == "agent"
            and re.search(r"уточнит[еь]|повторит[еь]\s+цифр|не\s+расслышал", turn.text, re.IGNORECASE)
        )
        if agent_clarifications >= 2:
            _set_route(outcome, campaign, "Требует проверки", "manager_review")

    _apply_campaign_rules(outcome.axes, campaign, extracted_fields, items, user_text)
    return outcome


def _classify_refusal(
    campaign: CampaignConfig, tech_status: TechStatusType, user_turns: list[TranscriptTurn], has_items: bool,
) -> FunnelOutcome | None:
    dnc_turn = next((t for t in user_turns if any(p.search(t.text) for p in _DO_NOT_CALL_PATTERNS)), None)
    non_target_turn = next((t for t in user_turns if any(p.search(t.text) for p in _NON_TARGET_PATTERNS)), None)
    if dnc_turn is not None:
        status: RefusalStatusType = "refused_do_not_call"
        reason = f"Отказ «Не звоните»: «{dnc_turn.text}»"
        stage = "Нецелевой" if non_target_turn is not None else "Требует проверки"
    elif non_target_turn is not None and not has_items:
        status = "refused_non_target"
        reason = f"Нецелевой контакт: «{non_target_turn.text}»"
        stage = "Нецелевой"
    else:
        return None
    return FunnelOutcome(
        CallAxes(
            tech_status=tech_status,
            funnel_stage=pick_stage(campaign, stage),
            next_action="manager_review",
            refusal_status=status,
        ),
        refusal_reason=reason,
    )


def _apply_callback(
    outcome: FunnelOutcome,
    campaign: CampaignConfig,
    signals: CallbackSignals,
    user_turns: list[TranscriptTurn],
    user_text: str,
    fields: dict[str, Any],
    provenance: dict[str, ProvenanceEntry],
    callback_crop: str | None,
) -> None:
    if signals.inbound_promise:
        _set_route(outcome, campaign, "Требует проверки", "complete")
        if "callback_at" in fields:
            fields["callback_at"] = None
            provenance.pop("extracted_fields.callback_at", None)
    elif signals.outbound_future:
        _set_route(outcome, campaign, "Будет продавать позже", "schedule_date")
        if fields.get("callback_at"):
            outcome.callback_scheduled_at = str(fields["callback_at"])
        elif re.search(r"после\s+уборки|в\s+поле", user_text, re.IGNORECASE):
            outcome.callback_scheduled_at = "После уборки"
        if "callback_crop" in fields and not fields.get("callback_crop") and callback_crop:
            fields["callback_crop"] = callback_crop
    elif signals.outbound_evening:
        _set_route(outcome, campaign, "Перезвонить вечером", "callback_evening")
        callback = str(fields.get("callback_at") or "18:30")
        if fields.get("callback_at") is None and "callback_at" in fields:
            fields["callback_at"] = callback
            cb_turn = next(
                (t for t in user_turns if any(p.search(t.text) for p in _EVENING_CALLBACK_PATTERNS)),
                None,
            )
            if cb_turn:
                provenance["extracted_fields.callback_at"] = transcript_source(cb_turn.text, cb_turn.timestamp_sec)
        outcome.callback_scheduled_at = callback


def _is_intermediary(text: str) -> bool:
    return bool(re.search(
        r"\b(?:(?:это|я)\s+(?:его|е[её]|их)?\s*(?:сын|дочь|жена|муж|брат|отец|мать)|я\s+(?:секретарь|бухгалтер|помощник))\b",
        text,
        re.IGNORECASE,
    ))


def _set_route(
    outcome: FunnelOutcome, campaign: CampaignConfig, stage: str, action: NextActionType,
) -> None:
    outcome.axes.funnel_stage = pick_stage(campaign, stage)
    outcome.axes.next_action = action


def _apply_campaign_rules(
    axes: CallAxes,
    campaign: CampaignConfig,
    extracted_fields: dict[str, Any],
    items: list[dict[str, Any]],
    user_text: str,
) -> None:
    for rule in campaign.funnel_rules.rules:
        if evaluate_single_rule(rule, campaign, extracted_fields, items, user_text, axes.tech_status):
            axes.funnel_stage = rule.target_stage or axes.funnel_stage
            axes.next_action = rule.next_action
            if rule.conditions is not None:
                if rule.decision:
                    axes.refusal_status = rule.decision
                    axes.next_action = "complete"
                break
