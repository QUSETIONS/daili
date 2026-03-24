"""Platform entity — inspired by Resin's Platform isolation and PoolX's Workspace model.

A Platform defines an isolated proxy pool with its own filtering rules,
routing strategy, and sticky session configuration.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .routing import RoutingStrategy

if TYPE_CHECKING:
    from .proxy import ProxyRecord


@dataclass(slots=True)
class Platform:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = "Default"
    # From Resin: regex filters on node tags
    tag_filters: list[str] = field(default_factory=list)
    # From Resin: region filters (ISO country codes, lowercase)
    region_filters: list[str] = field(default_factory=list)
    # From Resin: sticky session TTL in seconds
    sticky_ttl_seconds: float = 600.0
    # From Resin: routing strategy
    routing_strategy: RoutingStrategy = RoutingStrategy.BALANCED
    # From PoolX: listen port for this platform's proxy endpoint
    listen_port: int | None = None
    # Metadata
    description: str = ""
    enabled: bool = True

    def matches(self, proxy: ProxyRecord) -> bool:
        """Check if a proxy matches this platform's filters."""
        # Region filter
        if self.region_filters:
            proxy_region = (proxy.region or proxy.endpoint.region or "").lower()
            if proxy_region not in self.region_filters:
                return False

        # Tag filter (from Resin: all regex filters must match at least one tag)
        if self.tag_filters:
            proxy_tags = " ".join(proxy.tags) if proxy.tags else ""
            for pattern in self.tag_filters:
                try:
                    if not re.search(pattern, proxy_tags, re.IGNORECASE):
                        return False
                except re.error:
                    continue

        return True


# Default platform (from Resin: always exists, contains all nodes)
DEFAULT_PLATFORM = Platform(
    id="00000000-0000-0000-0000-000000000000",
    name="Default",
    description="Contains all available nodes",
)
