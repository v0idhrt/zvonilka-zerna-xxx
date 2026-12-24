from __future__ import annotations

from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

NextActionType = Literal[
    "complete",
    "retry",
    "callback_evening",
    "schedule_date",
    "manager_review",
]
FieldType = Literal["string", "number", "boolean", "enum", "datetime"]
KBFormat = Literal["markdown", "csv", "json", "text"]
ActionKind = Literal["read", "write"]
HttpMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]


class KBDocument(BaseModel):
    id: str
    title: str
    format: KBFormat = "markdown"
    content: str


class DialogKBConfig(BaseModel):
    agent_name: str
    company_name: str
    role: str
    goal: str
    first_message: str
    agent_gender: Literal["male", "female"] | None = None
    voice_id: str | None = None
    tts_speed: float | None = None
    tts_stability: float | None = None
    tts_similarity_boost: float | None = None
    filter_preset: str | None = None
    audio_distance: float | None = None
    room_reverb: str | None = None
    bg_sound: str | None = None
    bg_volume: float | None = None
    bg_noise_id: str | None = None
    gain_db: float | None = None
    messaging_profile_id: str | None = None
    script_guidelines: list[str] = Field(default_factory=list)
    objection_handlers: dict[str, str] = Field(default_factory=dict)
    kb_documents: list[KBDocument] = Field(default_factory=list)


class SchemaField(BaseModel):
    name: str
    label: str
    type: FieldType = "string"
    required: bool = False
    enum_values: list[str] | None = None
    description: str | None = None


class ItemsTableSchema(BaseModel):
    name: str = "offers"
    label: str = "Товарные позиции (1:N)"
    columns: list[SchemaField] = Field(default_factory=list)


class SchemaConfig(BaseModel):
    fields: list[SchemaField] = Field(default_factory=list)
    items_table: ItemsTableSchema | None = None


class FunnelCondition(BaseModel):
    field: str
    op: str
    value: str = ""
    mode: str = ""


class FunnelRule(BaseModel):
    id: str
    description: str
    condition: str
    target_stage: str
    next_action: NextActionType = "manager_review"
    conditions: list[FunnelCondition] | None = None
    join: Literal["AND", "OR"] = "AND"
    decision: Literal["refused_non_target", "refused_do_not_call"] | None = None


class FunnelRulesConfig(BaseModel):
    stages: list[str] = Field(default_factory=list)
    rules: list[FunnelRule] = Field(default_factory=list)


class ExternalActionConfig(BaseModel):
    name: str
    description: str
    kind: ActionKind = "read"
    method: HttpMethod = "GET"
    url: str
    timeout_ms: int = 3000
    use_idempotency_key: bool = False
    headers: dict[str, str] = Field(default_factory=dict)
    parameters_schema: dict[str, Any] = Field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )


class DeliveryConfig(BaseModel):
    provider: str = "voximplant_ru"
    caller_id: str = "+74950000000"
    timezone: str = "Europe/Moscow"
    work_window_start: str = "09:00"
    work_window_end: str = "20:00"
    max_retries: int = 3
    retry_interval_minutes: int = 30
    silence_hangup_seconds: int = 8
    post_call_webhook_url: str | None = None
    messaging_profile_id: str | None = None


class CampaignConfig(BaseModel):
    id: str
    name: str
    elevenlabs_agent_id: str | None = None
    last_synced_at: str | None = None
    dialog_kb: DialogKBConfig
    schema_config: SchemaConfig
    funnel_rules: FunnelRulesConfig
    actions: list[ExternalActionConfig] = Field(default_factory=list)
    delivery: DeliveryConfig = Field(default_factory=DeliveryConfig)


class SyncAgentResponse(BaseModel):
    synced: bool
    mode: Literal["live", "dry_run"]
    elevenlabs_agent_id: str | None = None
    compiled_system_prompt: str
    registered_tools: list[str]
    message: str


class AgentSyncPort(Protocol):
    async def sync_campaign_agent(self, campaign: CampaignConfig) -> SyncAgentResponse: ...


class DialerTogglePort(Protocol):
    def set_campaign_enabled(
        self,
        campaign_id: str,
        enabled: bool | None = None,
        concurrency: int | None = None,
    ) -> None: ...
