"""Lease entity — inspired by Resin's egress-IP-anchored sticky sessions.

Key insight from Resin: sticky sessions bind to EGRESS IP, not the proxy node.
If node A (egress 1.2.3.4) dies, node B with same egress 1.2.3.4 takes over seamlessly.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


@dataclass(slots=True)
class Lease:
    """A sticky session binding an account to an egress IP within a platform."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    platform_id: str = ""
    account: str = ""           # Business identity (e.g., "task_123", "user_tom")
    proxy_key: str = ""         # Currently bound proxy's identity key
    egress_ip: str = ""         # The IP anchor — this is what stays stable
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc) + timedelta(minutes=10))
    last_accessed: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def is_expired(self) -> bool:
        return datetime.now(timezone.utc) > self.expires_at

    def touch(self) -> None:
        """Update last accessed time (does NOT extend expiry — from Resin design)."""
        self.last_accessed = datetime.now(timezone.utc)

    def rebind(self, new_proxy_key: str) -> None:
        """Rebind to a different proxy with the same egress IP (same-IP failover)."""
        self.proxy_key = new_proxy_key
        self.last_accessed = datetime.now(timezone.utc)
