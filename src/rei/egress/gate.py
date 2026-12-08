import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

from rei.audit.writer import AuditLogWriter
from rei.capabilities.spec import DataClass
from rei.egress.redactor import Redactor
from rei.egress.socket_guard import EgressBlockedError as EgressBlockedError
from rei.policy.config import PolicyConfig
from rei.policy.schemas import PrivacyMode


@dataclass
class EgressPayloadPart:
    data_class: DataClass
    content: Any


@dataclass
class EgressRequest:
    destination: str
    purpose: str
    payload: list[EgressPayloadPart]
    turn_id: str
    consent_ref: str | None = None
    url: str | None = None
    method: str = "POST"
    headers: dict[str, str] | None = None
    timeout: Any = 30.0


# Modes in which user-approved connector hosts may be contacted
CONNECTOR_MODES = (PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED)
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


class EgressGate:
    def __init__(
        self,
        config: PolicyConfig,
        current_mode: PrivacyMode,
        connector_hosts: Callable[[], set[str]] = lambda: set(),
        audit: AuditLogWriter | None = None,
    ) -> None:
        self.config = config
        self.current_mode = current_mode
        self.redactor = Redactor(mask_pii=True)
        # Hosts of connectors the user has connected (e.g. imap.gmail.com)
        self.connector_hosts = connector_hosts
        self.audit = audit

    def _record_audit(self, event_type: str, **fields: Any) -> None:
        if self.audit is not None:
            self.audit.write_event(event_type, fields)

    def _assert_mode_allows(self, req: EgressRequest) -> None:
        if self.current_mode == PrivacyMode.LOCAL_ONLY:
            self._record_audit(
                "egress_blocked",
                stage="egress",
                destination=req.destination,
                purpose=req.purpose,
                turn_id=req.turn_id,
                status="blocked",
                reason="LOCAL_ONLY",
            )
            raise EgressBlockedError("Egress blocked in LOCAL_ONLY mode")

    def _is_connector_host(self, destination: str) -> bool:
        """Exact match, or a suffix entry starting with "." (e.g. ".googlevideo.com"
        for YouTube's per-stream hosts like rr3---sn-abc.googlevideo.com)."""
        host = destination.lower().rstrip(".")
        for entry in self.connector_hosts():
            entry = entry.lower()
            if host == entry or (entry.startswith(".") and host.endswith(entry)):
                return True
        return False

    def _assert_host_allowlisted(self, destination: str) -> None:
        if self._is_connector_host(destination):
            if self.current_mode not in CONNECTOR_MODES:
                self._record_audit(
                    "egress_blocked",
                    stage="egress",
                    destination=destination,
                    status="blocked",
                    reason="MODE_NOT_ALLOWED",
                )
                raise EgressBlockedError(f"Host {destination} not allowed in mode {self.current_mode.value}")
            return
        hosts = self.config.egress.get("hosts", {})
        if destination not in hosts:
            self._record_audit(
                "egress_blocked",
                stage="egress",
                destination=destination,
                status="blocked",
                reason="HOST_NOT_ALLOWLISTED",
            )
            raise EgressBlockedError(f"Host {destination} not in egress allowlist")
        host_config = hosts[destination]
        if self.current_mode.value.lower() not in [m.lower() for m in host_config.modes]:
            self._record_audit(
                "egress_blocked",
                stage="egress",
                destination=destination,
                status="blocked",
                reason="MODE_NOT_ALLOWED",
            )
            raise EgressBlockedError(f"Host {destination} not allowed in mode {self.current_mode.value}")

    def _assert_url_allowed(self, url: str) -> tuple[str, str]:
        url_policy = getattr(self.config, "url_policy", None)
        max_length = getattr(url_policy, "max_length", 2048) if url_policy else 2048
        if isinstance(max_length, int) and max_length > 0 and len(url) > max_length:
            raise EgressBlockedError(f"URL exceeds maximum length ({max_length})")

        parsed = urlparse(url)
        raw_schemes = list(getattr(url_policy, "schemes", [])) if url_policy else []
        allowed_schemes = [s.lower() for s in raw_schemes] if raw_schemes else ["https"]
        scheme = parsed.scheme.lower()
        if scheme not in allowed_schemes:
            raise EgressBlockedError(f"URL scheme {parsed.scheme!r} is not allowed")

        hostname = (parsed.hostname or "").lower().rstrip(".")
        if not hostname:
            raise EgressBlockedError("URL has no hostname")

        blocked_tlds = {
            t.lower().lstrip(".")
            for t in (getattr(url_policy, "blocked_tlds", []) if url_policy else [])
            if t.strip()
        }
        tld = hostname.rsplit(".", 1)[-1] if "." in hostname else ""
        if tld and tld in blocked_tlds:
            raise EgressBlockedError(f"URL TLD .{tld} is blocked")

        blocked_hosts = {
            h.lower().lstrip("*.").rstrip(".")
            for h in (getattr(url_policy, "blocked_hosts", []) if url_policy else [])
            if h.strip()
        }
        if any(hostname == bh or hostname.endswith("." + bh) for bh in blocked_hosts):
            raise EgressBlockedError(f"URL host {hostname} is blocked")

        return scheme, hostname

    def _assert_data_class_allowed(self, destination: str, max_class: DataClass) -> None:
        if max_class == DataClass.C3:
            raise EgressBlockedError("SECRET data (C3) cannot leave the device")
        hosts = self.config.egress.get("hosts", {})
        host_config = hosts.get(destination)
        if host_config is not None:
            limit_name = host_config.max_class.upper()
            if limit_name in DataClass.__members__:
                limit = DataClass[limit_name]
                if max_class.value > limit.value:
                    raise EgressBlockedError(
                        f"Data class {max_class.value} exceeds max_class {limit.value} for {destination}"
                    )

    def _require_valid_consent(self, consent_ref: str | None) -> None:
        if not consent_ref:  # simplified consent check
            raise EgressBlockedError("Missing valid consent for C2 data")

    def check_host(self, destination: str, purpose: str) -> None:
        """Gate a direct connection (IMAP/SMTP, streaming) made by an egress module.

        Raises EgressBlockedError unless the current mode allows network access
        and the host is allowlisted (policy.toml or a connected connector).
        """
        req = EgressRequest(destination=destination, purpose=purpose, payload=[], turn_id="system")
        self._assert_mode_allows(req)
        self._assert_host_allowlisted(destination)
        self._record_audit(
            "egress_connect",
            stage="egress",
            destination=destination,
            purpose=purpose,
            status="allowed",
        )

    async def send(self, req: EgressRequest) -> dict[str, Any]:
        import httpx

        self._assert_mode_allows(req)
        self._assert_host_allowlisted(req.destination)

        target_url = req.url or f"https://{req.destination}/"
        _, hostname = self._assert_url_allowed(target_url)
        if hostname != req.destination.lower().rstrip("."):
            raise EgressBlockedError(f"URL host {hostname} does not match destination {req.destination}")

        max_class = DataClass.C0
        raw_payloads: list[Any] = []
        for part in req.payload:
            if part.data_class.value > max_class.value:
                max_class = part.data_class
            raw_payloads.append(part.content)

        self._assert_data_class_allowed(req.destination, max_class)

        if max_class == DataClass.C2:
            self._require_valid_consent(req.consent_ref)

        # Redact payload
        redacted_payload, found_secret = self.redactor.redact_payload(raw_payloads)
        if found_secret:
            raise EgressBlockedError("SECRET data (C3) detected during redaction")

        payload_digest = hashlib.sha256(str(redacted_payload).encode()).hexdigest()
        json_body: Any = redacted_payload[0] if len(redacted_payload) == 1 else redacted_payload

        async with httpx.AsyncClient(timeout=req.timeout) as client:
            response = await client.request(
                req.method,
                target_url,
                headers=req.headers,
                json=json_body,
            )
            response.raise_for_status()

        self._record_audit(
            "egress_send",
            stage="egress",
            destination=req.destination,
            purpose=req.purpose,
            turn_id=req.turn_id,
            url=target_url,
            digest=payload_digest,
            status_code=response.status_code,
            status="sent",
        )
        return {
            "status": "sent",
            "status_code": response.status_code,
            "digest": payload_digest,
            "text": response.text,
        }

    def stream_download(
        self,
        url: str,
        target_path: Path,
        *,
        purpose: str = "file_download",
        chunk_size: int = 8192,
        timeout: float = 60.0,
        max_redirects: int = 5,
    ) -> dict[str, Any]:
        """Stream-download an HTTPS file through EgressGate and write to target_path."""
        import httpx

        current_url = url
        total_bytes = 0
        hasher = hashlib.sha256()

        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            for _ in range(max_redirects + 1):
                _, hostname = self._assert_url_allowed(current_url)
                req = EgressRequest(destination=hostname, purpose=purpose, payload=[], turn_id="system")
                self._assert_mode_allows(req)
                self._assert_host_allowlisted(hostname)

                with client.stream("GET", current_url) as response:
                    if response.status_code in _REDIRECT_STATUSES:
                        location = response.headers.get("location")
                        if not location:
                            raise EgressBlockedError("Redirect response missing Location header")
                        current_url = urljoin(current_url, location)
                        continue
                    response.raise_for_status()
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    with open(target_path, "wb") as f:
                        for chunk in response.iter_bytes(chunk_size=chunk_size):
                            f.write(chunk)
                            hasher.update(chunk)
                            total_bytes += len(chunk)
                    file_digest = hasher.hexdigest()
                    self._record_audit(
                        "egress_download",
                        stage="egress",
                        destination=hostname,
                        purpose=purpose,
                        url=current_url,
                        file=str(target_path),
                        bytes=total_bytes,
                        digest=file_digest,
                        status="downloaded",
                    )
                    return {
                        "status": "success",
                        "file": str(target_path),
                        "bytes": total_bytes,
                        "digest": file_digest,
                    }

        raise EgressBlockedError(f"Exceeded max redirects ({max_redirects})")

    async def post_http(
        self,
        destination: str,
        purpose: str,
        url: str,
        headers: dict[str, str],
        json_body: dict[str, Any],
        timeout: Any = None,
        data_class: DataClass = DataClass.C0,
        on_line: Callable[[str], None] | None = None,
    ) -> Any:
        import httpx

        req = EgressRequest(
            destination=destination,
            purpose=purpose,
            payload=[EgressPayloadPart(data_class=data_class, content=json_body)],
            turn_id="system",
        )
        self._assert_mode_allows(req)
        self._assert_host_allowlisted(req.destination)
        self._assert_data_class_allowed(req.destination, data_class)

        if data_class == DataClass.C2:
            self._require_valid_consent(None)

        redacted_payload, found_secret = self.redactor.redact_payload(json_body)
        if found_secret:
            raise EgressBlockedError("SECRET data (C3) detected during redaction")

        payload_digest = hashlib.sha256(str(redacted_payload).encode()).hexdigest()

        async with httpx.AsyncClient(timeout=timeout) as client:
            if on_line is None:
                response = await client.post(url, headers=headers, json=redacted_payload)
            else:
                async with client.stream("POST", url, headers=headers, json=redacted_payload) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        on_line(line)

        self._record_audit(
            "egress_http_post",
            stage="egress",
            destination=destination,
            purpose=purpose,
            url=url,
            digest=payload_digest,
            status="sent",
        )
        return response
