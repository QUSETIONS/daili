"""Deep AI-target verifier — secondary verification against real AI service endpoints.

This verifier probes endpoints that Cursor, Kiro, Windsurf, etc. actually use,
ensuring the proxy IP is not blocked by Cloudflare or other WAFs.
Only proxies that pass this deep check get promoted to GOLDEN tier.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from ..domain.proxy import ProxyEndpoint, VerificationResult

try:
    import httpx
except ImportError:  # pragma: no cover
    httpx = None


# These are the real endpoints that AI coding tools use.
# If a proxy can reach these without getting 403/captcha, it's GOLDEN.
AI_TARGET_PROBES = [
    ("https://authenticator.cursor.sh", 200, 403),          # Cursor auth — CF protected
    ("https://www.cursor.com", 200, 403),                    # Cursor homepage — CF protected
    ("https://api2.cursor.sh/auth/full_stripe_profile", 401, 403),  # Cursor API — 401 = reachable, 403 = blocked
    ("https://kiro.dev", 200, 403),                          # Kiro homepage
]


@dataclass(slots=True)
class DeepAIVerifier:
    """Verifies proxy quality against real AI service endpoints.
    
    A proxy passes if it can reach at least `min_pass` of the AI targets
    without being blocked by WAF/Cloudflare (i.e., NOT getting a 403).
    """
    timeout_seconds: float = 8.0
    min_pass: int = 2  # Must pass at least 2 out of the target probes

    def verify(self, endpoint: ProxyEndpoint) -> VerificationResult:
        if httpx is None:
            return VerificationResult(healthy=False, reason="httpx not installed")

        passed = 0
        total = len(AI_TARGET_PROBES)
        start = time.perf_counter()

        for url, ok_status, blocked_status in AI_TARGET_PROBES:
            try:
                with httpx.Client(
                    proxy=endpoint.as_url(),
                    timeout=self.timeout_seconds,
                    follow_redirects=True,
                    trust_env=False,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"},
                ) as client:
                    response = client.get(url)
                    # If we get the expected OK status or 401 (auth required but reachable), it's good.
                    # If we get 403 (Cloudflare block), it's bad.
                    if response.status_code != blocked_status:
                        passed += 1
            except Exception:
                # Connection error = proxy can't reach this target
                continue

        elapsed = time.perf_counter() - start

        if passed >= self.min_pass:
            # Score based on pass rate and speed
            pass_rate = passed / total
            speed_bonus = max(0.0, 1.0 - min(elapsed / (self.timeout_seconds * total), 0.95))
            score = (pass_rate * 0.7) + (speed_bonus * 0.3)
            return VerificationResult(
                healthy=True,
                score=score,
                reason=f"passed {passed}/{total} AI targets in {elapsed:.1f}s",
            )

        return VerificationResult(
            healthy=False,
            score=0.0,
            reason=f"only passed {passed}/{total} AI targets — likely WAF-blocked",
        )
