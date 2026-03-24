"""Subscription entity — inspired by Resin's subscription management.

Supports remote URL subscriptions and local content pasting,
with automatic refresh intervals.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class SourceType(str, Enum):
    REMOTE = "remote"   # URL to fetch subscription content from
    LOCAL = "local"     # Content pasted directly


@dataclass(slots=True)
class Subscription:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    source_type: SourceType = SourceType.REMOTE
    url: str = ""                   # For remote subscriptions
    content: str = ""               # For local subscriptions
    format: str = "auto"            # auto, clash, v2ray, singbox, plain
    update_interval_seconds: float = 300.0  # Default 5 min (from Resin)
    enabled: bool = True
    node_count: int = 0
    healthy_node_count: int = 0
    last_checked: datetime | None = None
    last_updated: datetime | None = None
    last_error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def needs_refresh(self) -> bool:
        if not self.enabled or self.source_type != SourceType.REMOTE:
            return False
        if self.last_checked is None:
            return True
        elapsed = (datetime.now(timezone.utc) - self.last_checked).total_seconds()
        return elapsed >= self.update_interval_seconds
