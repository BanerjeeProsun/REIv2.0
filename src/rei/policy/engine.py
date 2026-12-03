import hashlib
import hmac
import json
import time
import uuid
from typing import Any
from urllib.parse import urlparse

from rei.capabilities.registry import CapabilityRegistry, UnknownCapabilityError
from rei.capabilities.spec import RiskTier
from rei.intents.schemas import IntentProposal
from rei.policy.context import PolicyContext
from rei.policy.grant import GrantToken
from rei.policy.schemas import ConfirmLevel, Origin, PolicyDecision, Verdict


class PolicyEngine:
    def __init__(self, registry: CapabilityRegistry, config: dict[str, Any], grant_key: bytes) -> None:
        self.registry = registry
        self.config = config
        self.grant_key = grant_key
        self.policy_version = config.get("version", "unknown")

        self._usage: dict[str, list[float]] = {}
        self._parsed_rate_limits: dict[str, tuple[int, int]] = {}
        self._parse_config_rate_limits()

    def _parse_config_rate_limits(self) -> None:
        rl_conf = self.config.get("rate_limits", {})
        for cap, val in rl_conf.items():
            try:
                limit_str, period_str = val.split("/")
                limit = int(limit_str)
                period_s = 60 if period_str == "min" else 3600 if period_str == "hour" else 1
                self._parsed_rate_limits[cap] = (limit, period_s)
            except (ValueError, AttributeError):
                continue

    def decide(self, intent: IntentProposal, ctx: PolicyContext) -> PolicyDecision:
        try:
            # 1. Integrity
            try:
                spec = self.registry.get_spec(intent.capability)
            except UnknownCapabilityError:
                return self._deny("UNKNOWN_CAPABILITY")

            if spec.version != intent.capability_version:
                return self._deny("VERSION_MISMATCH")

            try:
                spec.args_model.model_validate(intent.args)
            except Exception:
                return self._deny("SCHEMA_INVALID")

            # 2. Kill switches
            if self.config.get("defaults", {}).get("safe_mode"):
                return self._deny("SAFE_MODE")

            disabled = self.config.get("disabled", {}).get("capabilities", [])
            if intent.capability in disabled:
                return self._deny("CAPABILITY_DISABLED")

            if ctx.privacy_mode not in spec.modes:
                return self._deny("MODE_NOT_ALLOWED")

            # 3. Origin
            if ctx.origin == Origin.WORKER and not getattr(spec, "worker_allowed", False):
                # The capability spec doesn't have worker_allowed explicitly in the snippet
                # but it's an architecture rule.
                # Let's say if we didn't add it, we check if it's there.
                return self._deny("ORIGIN_WORKER_NOT_ALLOWED")

            # 4. Taint
            if ctx.taint and not spec.allow_when_tainted:
                return self._deny("TAINTED_BLOCKED")

            # 5. Data egress
            if spec.network:
                # Egress pre-check mock
                if ctx.privacy_mode.value == "LOCAL_ONLY":
                    return self._deny("EGRESS_BLOCKED_LOCAL_ONLY")

            # 5b. URL policy for web.open_url and files.download
            if intent.capability in ("web.open_url", "files.download"):
                url_denial = self._check_url_policy(intent)
                if url_denial is not None:
                    return url_denial

            # 6. Rate limits
            now = time.time()
            if intent.capability in self._parsed_rate_limits:
                limit, period_s = self._parsed_rate_limits[intent.capability]
            elif spec.rate_limit:
                limit, period_s = spec.rate_limit.limit, spec.rate_limit.period_s
            else:
                limit, period_s = 9999, 1

            history = self._usage.get(intent.capability, [])
            history = [t for t in history if now - t < period_s]
            self._usage[intent.capability] = history

            if len(history) >= limit:
                return self._deny("RATE_LIMITED")

            # 7 & 8 & 9. Base tier, Escalation, Pre-authorisation
            pre_auths = self.config.get("preauthorise", {}).get("allowed", [])
            is_pre_auth = (
                intent.capability in pre_auths
                and ctx.origin in (Origin.USER_VOICE, Origin.USER_TYPED)
                and not ctx.taint
            )

            if spec.tier in (RiskTier.R0, RiskTier.R1):
                if ctx.taint:
                    return self._escalate(ConfirmLevel.VOICE_OR_CLICK, "TAINT_ESCALATION")
                return self._allow()

            elif spec.tier == RiskTier.R2:
                if is_pre_auth:
                    return self._allow()
                if ctx.taint:
                    return self._escalate(ConfirmLevel.CLICK, "TAINT_ESCALATION")
                return self._escalate(ConfirmLevel.VOICE_OR_CLICK, "TIER_R2")

            elif spec.tier == RiskTier.R3:
                if ctx.taint:
                    return self._escalate(ConfirmLevel.CLICK_WITH_REVIEW, "TAINT_ESCALATION")
                return self._escalate(ConfirmLevel.CLICK, "TIER_R3")

            # 10. Default
            return self._deny("NO_RULE")

        except Exception:
            # POL-02: Any exception yields DENY
            return self._deny("INTERNAL_ERROR")

    def issue_grant(
        self, intent: IntentProposal, ctx: PolicyContext, decision: PolicyDecision
    ) -> tuple[GrantToken, str]:
        # Record usage for rate limiting
        history = self._usage.setdefault(intent.capability, [])
        history.append(time.time())

        # Single-use bound token
        spec = self.registry.get_spec(intent.capability)

        args_sha256 = hashlib.sha256(self._canonical_json(intent.args)).hexdigest()

        token = GrantToken(
            grant_id=str(uuid.uuid4()),
            turn_id=ctx.turn_id,
            capability=intent.capability,
            capability_version=intent.capability_version,
            args_sha256=args_sha256,
            tier=spec.tier.value,
            confirmed_by=decision.confirm_level.value if decision.confirm_level else "NONE",
            taint=[str(t) for t in ctx.taint],
            issued_at=time.time(),
            expires_at=time.time() + 30.0,
            nonce=uuid.uuid4().hex
        )

        mac = self._compute_mac(token)
        return token, mac

    def _canonical_json(self, data: Any) -> bytes:
        return json.dumps(data, separators=(',', ':'), sort_keys=True).encode('utf-8')

    def _compute_mac(self, token: GrantToken) -> str:
        payload = self._canonical_json(token.model_dump())
        return hmac.new(self.grant_key, payload, hashlib.sha256).hexdigest()

    def _deny(self, reason: str) -> PolicyDecision:
        return PolicyDecision(Verdict.DENY, None, (reason,), self.policy_version)

    def _allow(self) -> PolicyDecision:
        return PolicyDecision(Verdict.ALLOW, None, ("ALLOW",), self.policy_version)

    def _escalate(self, level: ConfirmLevel, reason: str) -> PolicyDecision:
        return PolicyDecision(Verdict.CONFIRM, level, (reason,), self.policy_version)

    def _check_url_policy(self, intent: IntentProposal) -> PolicyDecision | None:
        raw_url = intent.args.get("url")
        if raw_url is None:
            return self._deny("URL_INVALID")
        url_str = str(raw_url)

        raw_policy = self.config.get("url_policy")
        if raw_policy is not None and hasattr(raw_policy, "model_dump"):
            url_policy: dict[str, Any] = raw_policy.model_dump()
        elif isinstance(raw_policy, dict):
            url_policy = raw_policy
        else:
            url_policy = {}

        max_length = url_policy.get("max_length", 2048)
        if isinstance(max_length, int) and max_length > 0 and len(url_str) > max_length:
            return self._deny("URL_TOO_LONG")

        parsed = urlparse(url_str)
        schemes_cfg = url_policy.get("schemes")
        allowed_schemes = (
            [str(s).lower() for s in schemes_cfg]
            if isinstance(schemes_cfg, list)
            else ["https"]
        )
        if allowed_schemes and parsed.scheme.lower() not in allowed_schemes:
            return self._deny("URL_SCHEME_BLOCKED")

        hostname = (parsed.hostname or "").lower().rstrip(".")
        if not hostname:
            return self._deny("URL_INVALID")

        blocked_tlds = {
            str(t).lower().lstrip(".")
            for t in url_policy.get("blocked_tlds", [])
            if str(t).strip()
        }
        tld = hostname.rsplit(".", 1)[-1] if "." in hostname else ""
        if tld and tld in blocked_tlds:
            return self._deny("URL_TLD_BLOCKED")

        blocked_hosts = {
            str(h).lower().lstrip("*.").rstrip(".")
            for h in url_policy.get("blocked_hosts", [])
            if str(h).strip()
        }
        if any(hostname == bh or hostname.endswith("." + bh) for bh in blocked_hosts):
            return self._deny("URL_HOST_BLOCKED")

        return None
