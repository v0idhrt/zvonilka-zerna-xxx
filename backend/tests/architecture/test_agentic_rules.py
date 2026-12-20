from __future__ import annotations

from scripts.check_architecture import load_policy, run_checks


def test_agentic_architecture_rules_have_zero_violations() -> None:
    """Enforces ARCH001-ARCH006 across backend/app and backend/tests."""
    violations = run_checks(target_slice=None)
    assert not violations, "Architectural violations detected:\n" + "\n".join(violations)


def test_architecture_policy_covers_all_9_runtime_json_files() -> None:
    policy = load_policy()
    owners = policy.get("json_owners", {})
    expected_files = {
        "idempotency.json",
        "campaigns.json",
        "contacts.json",
        "calls.json",
        "refusals.json",
        "messages.json",
        "messaging_profiles.json",
        "dialer_state.json",
        "ui_workspace.json",
    }
    assert set(owners.keys()) == expected_files


def test_zero_legacy_exemptions_and_all_slices_present() -> None:
    policy = load_policy()
    exempt = policy.get("migration", {}).get("legacy_exempt_prefixes", [])
    assert exempt == [], f"Legacy exemptions must remain empty after migration: {exempt}"

    layers = policy.get("layers", {})
    expected_slices = {k for k in layers if k != "kernel"}
    assert len(expected_slices) == 16
