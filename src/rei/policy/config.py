import tomllib
from pathlib import Path
from typing import Dict, List

from pydantic import BaseModel, ConfigDict, Field


class DefaultsConfig(BaseModel):
    model_config = ConfigDict(strict=True)
    confirm_timeout_s: int
    voice_confirm_window_s: int
    max_intents_per_turn: int


class PreauthoriseConfig(BaseModel):
    model_config = ConfigDict(strict=True)
    allowed: List[str]


class DisabledConfig(BaseModel):
    model_config = ConfigDict(strict=True)
    capabilities: List[str]


class UrlPolicyConfig(BaseModel):
    model_config = ConfigDict(strict=True)
    schemes: List[str]
    blocked_tlds: List[str]
    blocked_hosts_file: str
    max_length: int
    blocked_hosts: List[str] = Field(default_factory=list)


class EgressHostConfig(BaseModel):
    model_config = ConfigDict(strict=True)
    modes: List[str]
    purpose: str
    max_class: str = "C3"  # default


class PolicyConfig(BaseModel):
    model_config = ConfigDict(strict=True)
    version: str
    defaults: DefaultsConfig
    rate_limits: Dict[str, str]
    preauthorise: PreauthoriseConfig
    disabled: DisabledConfig
    url_policy: UrlPolicyConfig
    egress: Dict[str, Dict[str, EgressHostConfig]] = Field(default_factory=dict)


def _load_blocked_hosts(policy_path: Path, blocked_hosts_file: str) -> list[str]:
    entry_path = blocked_hosts_file.strip()
    if not entry_path:
        return []
    hosts_path = Path(entry_path)
    if not hosts_path.is_absolute():
        hosts_path = policy_path.resolve().parent / hosts_path
    if not hosts_path.is_file():
        return []
    hosts: list[str] = []
    with open(hosts_path, "r", encoding="utf-8") as f:
        for line in f:
            host = line.split("#", 1)[0].strip().lower().rstrip(".")
            if host:
                hosts.append(host)
    return hosts


def load_policy_config(path: str) -> PolicyConfig:
    policy_path = Path(path)
    with open(policy_path, "rb") as f:
        data = tomllib.load(f)
    config = PolicyConfig.model_validate(data)
    blocked_hosts = _load_blocked_hosts(policy_path, config.url_policy.blocked_hosts_file)
    if blocked_hosts:
        config = config.model_copy(
            update={"url_policy": config.url_policy.model_copy(update={"blocked_hosts": blocked_hosts})}
        )
    return config
