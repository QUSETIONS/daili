"""Sticky session router — implements Resin's egress-IP-anchored lease system.

Core design from Resin:
- Lease table per Platform: account → Lease
- Sticky anchor = egress IP (NOT the node itself)
- Same-IP failover: if bound node dies, find another node with same egress → seamless
- Lease has fixed TTL, touch updates last_accessed but does NOT extend expiry
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from ..domain.lease import Lease
from ..domain.platform import Platform
from ..domain.proxy import ProxyRecord, ProxyStatus
from ..domain.routing import RoutingStrategy, p2c_select

logger = logging.getLogger("proxy_pool.application.sticky_router")


class StickyRouter:
    """Per-platform sticky session manager.

    From Resin's routing flow:
    1. Account empty → random route, no lease
    2. Lease table HIT + not expired + node available → use existing
    3. Lease table HIT but node gone → same-IP failover
    4. Lease table MISS or expired → P2C select → create new lease
    """

    def __init__(self) -> None:
        # platform_id → {account → Lease}
        self._leases: Dict[str, Dict[str, Lease]] = defaultdict(dict)
        # platform_id → {egress_ip → lease_count}  (from Resin: IPLoadStats)
        self._ip_load: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))

    def route(
        self,
        platform: Platform,
        candidates: list[ProxyRecord],
        account: str | None = None,
    ) -> ProxyRecord | None:
        """Route a request through the platform's proxy pool.

        Args:
            platform: The platform configuration
            candidates: Available proxies for this platform
            account: Business identity for sticky session (None = random)

        Returns:
            Selected ProxyRecord or None if pool empty
        """
        if not candidates:
            return None

        # No account → random route, no lease
        if not account:
            return p2c_select(candidates, platform.routing_strategy)

        # Check existing lease
        platform_leases = self._leases.get(platform.id, {})
        existing_lease = platform_leases.get(account)

        if existing_lease and not existing_lease.is_expired:
            # Find the bound node
            bound_node = _find_by_key(candidates, existing_lease.proxy_key)
            if bound_node and bound_node.egress_ip == existing_lease.egress_ip:
                # Lease HIT — use existing node
                existing_lease.touch()
                return bound_node
            else:
                # Node gone or IP changed → same-IP failover
                same_ip = _find_by_egress_ip(candidates, existing_lease.egress_ip)
                if same_ip:
                    existing_lease.rebind(same_ip.identity)
                    logger.info(f"Same-IP failover for {account}: {existing_lease.proxy_key} → {same_ip.identity}")
                    return same_ip
                else:
                    # No same-IP node available → release old lease, create new
                    self._release_lease(platform.id, account)

        # Lease MISS or expired → P2C select → new lease
        selected = p2c_select(candidates, platform.routing_strategy)
        if selected:
            self._create_lease(platform, account, selected)
        return selected

    def _create_lease(self, platform: Platform, account: str, proxy: ProxyRecord) -> Lease:
        """Create a new lease binding account to proxy's egress IP."""
        lease = Lease(
            platform_id=platform.id,
            account=account,
            proxy_key=proxy.identity,
            egress_ip=proxy.egress_ip or "",
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=platform.sticky_ttl_seconds),
        )
        self._leases[platform.id][account] = lease
        if lease.egress_ip:
            self._ip_load[platform.id][lease.egress_ip] += 1
        logger.debug(f"New lease: {account} → {proxy.identity} (IP: {lease.egress_ip})")
        return lease

    def _release_lease(self, platform_id: str, account: str) -> None:
        """Release an existing lease."""
        platform_leases = self._leases.get(platform_id, {})
        lease = platform_leases.pop(account, None)
        if lease and lease.egress_ip:
            load = self._ip_load.get(platform_id, {})
            if lease.egress_ip in load:
                load[lease.egress_ip] = max(0, load[lease.egress_ip] - 1)

    def cleanup_expired(self) -> int:
        """Clean up all expired leases. Returns count of cleaned leases."""
        cleaned = 0
        for platform_id in list(self._leases.keys()):
            for account in list(self._leases[platform_id].keys()):
                lease = self._leases[platform_id][account]
                if lease.is_expired:
                    self._release_lease(platform_id, account)
                    cleaned += 1
        return cleaned

    def get_lease_count(self, platform_id: str, egress_ip: str) -> int:
        """Get the number of active leases for an egress IP (for P2C scoring)."""
        return self._ip_load.get(platform_id, {}).get(egress_ip, 0)

    def get_active_leases(self, platform_id: str | None = None) -> list[Lease]:
        """List all active (non-expired) leases."""
        result: list[Lease] = []
        for pid, leases in self._leases.items():
            if platform_id and pid != platform_id:
                continue
            for lease in leases.values():
                if not lease.is_expired:
                    result.append(lease)
        return result

    def stats(self) -> dict[str, int]:
        """Return summary stats."""
        total = sum(len(leases) for leases in self._leases.values())
        active = len(self.get_active_leases())
        return {"total_leases": total, "active_leases": active}


def _find_by_key(candidates: list[ProxyRecord], key: str) -> ProxyRecord | None:
    for c in candidates:
        if c.identity == key:
            return c
    return None


def _find_by_egress_ip(candidates: list[ProxyRecord], egress_ip: str) -> ProxyRecord | None:
    """Find best available node with the same egress IP (from Resin: linear scan, pick lowest latency)."""
    if not egress_ip:
        return None
    matches = [c for c in candidates if c.egress_ip == egress_ip]
    if not matches:
        return None
    # Pick lowest latency (from Resin: cold path, linear scan is acceptable)
    return min(matches, key=lambda m: m.avg_latency_ms or float("inf"))
