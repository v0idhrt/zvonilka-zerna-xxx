from __future__ import annotations

from pathlib import Path

from fastapi import Request

from app.kernel.clock import Clock, SystemClock
from app.kernel.events import EventBus
from app.kernel.http import HttpClientFactory
from app.kernel.idempotency import IdempotencyStore
from app.kernel.json_store import JsonStore
from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallsRepository, CallsService, RefusalsRepository
from app.modules.campaigns.public import CampaignRepository, CampaignsService
from app.modules.contacts.public import ContactsRepository, ContactsService
from app.modules.dialer.public import DialerRepository, DialerService
from app.modules.export.public import ExportService
from app.modules.extraction.public import ExtractionService
from app.modules.messaging.public import MessagingRepository, MessagingService
from app.modules.mock_external.public import MockExternalService
from app.modules.postcall.public import PostcallService
from app.modules.system.public import SystemService
from app.modules.telephony.public import TelephonyService
from app.modules.tools.public import ToolsService
from app.modules.voice.public import VoiceService
from app.modules.workspace.public import WorkspaceRepository, WorkspaceService


class RuntimeContainer:
    """Explicit DI container assembling L0 kernel + all 15 vertical domain slices without globals."""

    def __init__(
        self,
        *,
        runtime_dir: Path | None = None,
        env_path: Path | None = None,
        load_process_env: bool = True,
        clock: Clock | None = None,
    ) -> None:
        self.clock: Clock = clock or SystemClock()
        self.events = EventBus()
        self.json_store = JsonStore(runtime_dir=runtime_dir)
        self.idempotency = IdempotencyStore(self.json_store)
        self.settings_manager = SettingsManager(env_path=env_path, load_process_env=load_process_env)
        self.http_factory = HttpClientFactory()
        self._init_repositories()
        self._init_services()

    def _init_repositories(self) -> None:
        self.campaigns_repo = CampaignRepository(self.json_store)
        self.contacts_repo = ContactsRepository(self.json_store)
        self.calls_repo = CallsRepository(self.json_store)
        self.refusals_repo = RefusalsRepository(self.json_store)
        self.messaging_repo = MessagingRepository(self.json_store)
        self.dialer_repo = DialerRepository(self.json_store)
        self.workspace_repo = WorkspaceRepository(self.json_store)

    def _init_services(self) -> None:
        self.mock_external = MockExternalService(clock=self.clock)
        self.campaigns = CampaignsService(self.campaigns_repo, self.events)
        self.contacts = ContactsService(self.contacts_repo)
        self.calls = CallsService(
            self.calls_repo,
            self.refusals_repo,
            self.contacts,
            self.settings_manager,
        )
        self.messaging = MessagingService(
            self.messaging_repo,
            self.campaigns_repo,
            self.settings_manager,
        )
        self.extraction = ExtractionService(self.settings_manager)
        self.voice = VoiceService(self.settings_manager)
        self.tools = ToolsService(
            self.campaigns,
            self.calls,
            self.messaging,
            self.idempotency,
            self.http_factory,
        )
        self.postcall = PostcallService(
            self.campaigns,
            self.contacts,
            self.calls,
            self.extraction,
            self.voice,
            self.tools,
            self.settings_manager,
            self.http_factory,
        )
        self.telephony = TelephonyService(
            self.settings_manager,
            self.campaigns,
            self.contacts,
            self.calls,
            self.idempotency,
            postcall_port=self.postcall,
        )
        self.dialer = DialerService(
            self.dialer_repo,
            self.campaigns,
            self.contacts,
            self.calls,
            self.events,
            dial_port=self.telephony,
        )
        self.telephony.mobile.pause_queues = self.dialer.pause_mobile_campaigns
        self.telephony.mobile.can_dial = self.dialer.mobile_contact_enabled
        self.system = SystemService(
            self.settings_manager,
            self.campaigns_repo,
            self.events,
            voice=self.voice,
        )
        self.export = ExportService(self.campaigns, self.calls)
        self.workspace = WorkspaceService(
            self.workspace_repo,
            self.settings_manager,
            self.campaigns,
            self.contacts,
            self.calls,
            telephony_port=self.telephony,
            dialer_port=self.dialer,
        )

        # Cross-layer Protocol port bindings
        self.campaigns.bind_agent_sync(self.voice)
        self.campaigns.bind_dialer_toggle(self.dialer)


def get_container(request: Request) -> RuntimeContainer:
    return request.app.state.container
