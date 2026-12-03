from pathlib import Path

from rei.capabilities.builtin import register_builtin
from rei.capabilities.registry import CapabilityRegistry
from rei.connectors.email import email_list_spec, email_read_spec, email_send_spec
from rei.connectors.music import music_play_spec
from rei.policy.config import load_policy_config


def test_load_policy_config() -> None:
    config = load_policy_config("src/rei/policy/policy.toml")
    assert config.version == "2026.09.1"
    assert "web.open_url" in config.rate_limits
    assert "integrate.api.nvidia.com" in config.egress.get("hosts", {})
    assert "blocked.invalid" in config.url_policy.blocked_hosts


def test_policy_config_loads_blocklist_from_file(tmp_path: Path) -> None:
    blocklist = tmp_path / "custom_blocklist.txt"
    blocklist.write_text(
        "# Comment line\n"
        "\n"
        "Evil.Example.com.  # inline comment\n"
        "phishing.test\n",
        encoding="utf-8",
    )
    toml_path = tmp_path / "policy.toml"
    toml_path.write_text(
        'version = "1.0"\n'
        "[defaults]\n"
        "confirm_timeout_s = 30\n"
        "voice_confirm_window_s = 10\n"
        "max_intents_per_turn = 3\n"
        "[rate_limits]\n"
        "[preauthorise]\n"
        "allowed = []\n"
        "[disabled]\n"
        "capabilities = []\n"
        "[url_policy]\n"
        'schemes = ["https"]\n'
        'blocked_tlds = ["zip", "mov"]\n'
        'blocked_hosts_file = "custom_blocklist.txt"\n'
        "max_length = 2048\n",
        encoding="utf-8",
    )

    config = load_policy_config(str(toml_path))
    assert config.url_policy.blocked_hosts == ["evil.example.com", "phishing.test"]


def test_policy_toml_capability_ids_match_registered_capabilities() -> None:
    reg = CapabilityRegistry()
    register_builtin(reg)
    for spec in (email_list_spec, email_read_spec, email_send_spec, music_play_spec):
        reg.register(spec, lambda args: {})
    known_ids = {s.id for s in reg.get_all_specs()}

    config = load_policy_config("src/rei/policy/policy.toml")
    assert "email.list_recent" in config.preauthorise.allowed
    assert set(config.preauthorise.allowed) <= known_ids
    assert set(config.rate_limits.keys()) <= known_ids
    assert set(config.disabled.capabilities) <= known_ids
