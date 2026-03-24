from __future__ import annotations

import time

from ..domain.proxy import ProxyEndpoint, VerificationResult

try:
    import httpx
except ImportError:  # pragma: no cover - optional dependency
    httpx = None


class HttpxProxyVerifier:
    def __init__(self, probe_url: str, timeout_seconds: float = 5.0) -> None:
        self._probe_url = probe_url
        self._timeout_seconds = timeout_seconds

    def verify(self, endpoint: ProxyEndpoint) -> VerificationResult:
        if httpx is None:
            return VerificationResult(healthy=False, reason="httpx is not installed")

        start = time.perf_counter()
        try:
            with httpx.Client(
                proxy=endpoint.as_url(),
                timeout=self._timeout_seconds,
                follow_redirects=True,
                trust_env=False,
            ) as client:
                response = client.get(self._probe_url)

            elapsed = time.perf_counter() - start
            if 200 <= response.status_code < 300:
                score = max(0.0, 1.0 - min(elapsed / self._timeout_seconds, 0.95))
                return VerificationResult(healthy=True, score=score)

            return VerificationResult(healthy=False, reason=f"unexpected status: {response.status_code}")
        except Exception as exc:
            return VerificationResult(healthy=False, reason=str(exc))

