from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

from app.kernel.json_store import JsonStore
from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallsRepository, CallsService, RefusalsRepository
from app.modules.contacts.public import ContactsRepository, ContactsService
from app.modules.telephony.mobile_host import MobileHost, configured_phone_macs, phone_state
from app.modules.telephony.mobile_line import MobileLine


def _build_mobile_line(tmp_path: Path) -> MobileLine:
    kit = tmp_path / "asterisk"
    mobile_dir = kit / ".mobile"
    mobile_dir.mkdir(parents=True)
    (kit / "ari_elevenlabs_bridge.js").write_text("// stub\n", encoding="utf-8")
    (mobile_dir / ".env").write_text(
        "ASTERISK_ARI_URL=http://127.0.0.1:8088/ari\n"
        "ASTERISK_ARI_USERNAME=u\n"
        "ASTERISK_ARI_PASSWORD=p\n"
        "ASTERISK_STASIS_APP=zvonilka-ai\n",
        encoding="utf-8",
    )
    (mobile_dir / "chan_mobile.conf").write_text(
        "[general]\ninterval=2\n[adapter]\nid=laptop\naddress=AC:45:EF:5D:E7:0A\n"
        "[galaxy]\naddress=c4:18:e9:30:94:4a\nport=4\nadapter=laptop\n",
        encoding="utf-8",
    )
    settings = SettingsManager(tmp_path / ".env", load_process_env=False)
    settings.settings.elevenlabs_api_key = "test-key"
    store = JsonStore(tmp_path / "rt")
    calls = CallsService(
        CallsRepository(store),
        RefusalsRepository(store),
        ContactsService(ContactsRepository(store)),
        settings,
    )
    host = MobileHost(settings, kit=kit)
    return MobileLine(host, calls, AsyncMock(return_value={"ok": True}))


def test_configured_phone_macs_and_phone_state(tmp_path: Path) -> None:
    line = _build_mobile_line(tmp_path)
    assert configured_phone_macs(line.host.kit / ".mobile" / "chan_mobile.conf") == ["C4:18:E9:30:94:4A"]
    assert phone_state("galaxy C4:18:E9:30:94:4A 0 laptop Yes Free No") == "ready"
    assert phone_state("galaxy C4:18:E9:30:94:4A 0 laptop No None No") == "connecting"


async def test_connect_returns_ready_immediately_when_phone_already_connected(tmp_path: Path) -> None:
    line = _build_mobile_line(tmp_path)
    line.host.ensure = AsyncMock()  # type: ignore[method-assign]
    line.host.probe = AsyncMock(return_value=("ready", set()))  # type: ignore[method-assign]
    line.host.stop = AsyncMock()  # type: ignore[method-assign]
    try:
        res = await line.connect()
        assert res["enabled"] is True
        assert res["state"] == "ready"
        assert res["ready"] is True
        assert line.host.probe.await_count == 1
    finally:
        await line.disconnect(shutdown=True)


async def test_connect_waits_for_hfp_handover_when_bluez_already_connected(tmp_path: Path) -> None:
    line = _build_mobile_line(tmp_path)
    line.host.ensure = AsyncMock()  # type: ignore[method-assign]
    line.host.is_bluez_connected = AsyncMock(return_value=True)  # type: ignore[method-assign]
    # Simulate 2 transitional "connecting" probes while chan_mobile takes RFCOMM from WirePlumber, then "ready"
    line.host.probe = AsyncMock(  # type: ignore[method-assign]
        side_effect=[("connecting", set()), ("connecting", set()), ("ready", set())],
    )
    line.host.stop = AsyncMock()  # type: ignore[method-assign]
    try:
        res = await line.connect()
        assert res["enabled"] is True
        assert res["state"] == "ready"
        assert res["ready"] is True
        assert line.host.probe.await_count == 3
    finally:
        await line.disconnect(shutdown=True)


async def test_connect_exits_fast_when_phone_not_connected_to_bluez(tmp_path: Path) -> None:
    line = _build_mobile_line(tmp_path)
    line.host.ensure = AsyncMock()  # type: ignore[method-assign]
    line.host.is_bluez_connected = AsyncMock(return_value=False)  # type: ignore[method-assign]
    line.host.probe = AsyncMock(return_value=("connecting", set()))  # type: ignore[method-assign]
    line.host.stop = AsyncMock()  # type: ignore[method-assign]
    try:
        res = await line.connect()
        assert res["enabled"] is True
        assert res["state"] == "connecting"
        assert res["ready"] is False
        assert line.host.probe.await_count == 3
    finally:
        await line.disconnect(shutdown=True)


async def test_release_desktop_hfp_disconnects_bluez_hfp_profiles(tmp_path: Path, monkeypatch) -> None:
    line = _build_mobile_line(tmp_path)
    calls: list[tuple[str, ...]] = []

    async def fake_busctl(*args: str, timeout: float = 1.5) -> tuple[int, str]:
        calls.append(args)
        if args[:2] == ("tree", "--list"):
            return 0, "/org/bluez/hci0\n/org/bluez/hci0/dev_C4_18_E9_30_94_4A"
        if args[:1] == ("get-property",):
            return 0, "b true"
        if args[:1] == ("call",) and args[-1].startswith("0000111f"):
            return 0, ""
        return 1, ""

    monkeypatch.setattr("app.modules.telephony.mobile_host._busctl", fake_busctl)
    assert await line.host.is_bluez_connected() is True
    assert await line.host.release_desktop_hfp() is True
    disconnect_uuids = [c[-1] for c in calls if c[:1] == ("call",)]
    assert "0000111f-0000-1000-8000-00805f9b34fb" in disconnect_uuids
