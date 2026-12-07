"""Communication logging and controlled impairment (delay, drop, agent outage) for MAS experiments."""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from aerodiag.models.ontology import ACLPayload, MessageLogEntry


@dataclass
class ImpairmentConfig:
    """Controlled experimental perturbations for E6/E7 (offline simulation only)."""

    message_drop_prob: float = 0.0
    message_delay_ms: float = 0.0
    disabled_agents: set[str] = field(default_factory=set)
    disable_sensor_integrity: bool = False  # E7 ablation: turn off Agent D
    disable_cross_queries: bool = False     # E7 ablation: turn off A/B/C boundary queries
    seed: int = 42


class CommunicationBusMonitor:
    """Thread/async-safe audit log and impairment simulator for real SPADE XMPP messages."""

    def __init__(
        self,
        impairment: ImpairmentConfig | None = None,
        on_message: Callable[[MessageLogEntry], Any] | None = None,
    ) -> None:
        self.impairment = impairment or ImpairmentConfig()
        self._rng = random.Random(self.impairment.seed)
        self.entries: list[MessageLogEntry] = []
        self._seq = 0
        self._on_message = on_message
        self.total_bytes = 0

    def should_drop(self, sender_id: str, recipient_id: str) -> str | None:
        """Return failure/drop reason if the message cannot be delivered, else None."""
        if sender_id in self.impairment.disabled_agents:
            return "sender_unavailable"
        if recipient_id in self.impairment.disabled_agents:
            return "recipient_unavailable"
        if self.impairment.disable_sensor_integrity and (
            sender_id == "sensor_agent" or recipient_id == "sensor_agent"
        ):
            return "ablation_sensor_agent_disabled"
        if self.impairment.message_drop_prob > 0.0 and self._rng.random() < self.impairment.message_drop_prob:
            return "dropped"
        return None

    async def apply_delay(self) -> bool:
        if self.impairment.message_delay_ms > 0.0:
            await asyncio.sleep(self.impairment.message_delay_ms / 1000.0)
            return True
        return False

    def record(
        self,
        payload: ACLPayload,
        outcome: str,
        raw_size_bytes: int = 0,
    ) -> MessageLogEntry:
        self._seq += 1
        self.total_bytes += raw_size_bytes
        summary = payload.explanation or (
            f"{payload.performative.value.upper()} {payload.component_id or ''} "
            f"req={payload.requested_info} ev={list(payload.evidence_values.keys())}"
        ).strip()
        entry = MessageLogEntry(
            seq=self._seq,
            message_id=payload.message_id,
            conversation_id=payload.conversation_id,
            sender=payload.sender,
            recipient=payload.recipient,
            performative=payload.performative,
            observation_timestamp_s=payload.observation_timestamp_s,
            wall_timestamp_utc=datetime.now(timezone.utc).isoformat(),
            component_id=payload.component_id,
            evidence_summary=summary[:180],
            outcome=outcome,  # type: ignore[arg-type]
            payload=payload.model_dump(),
        )
        self.entries.append(entry)
        if self._on_message is not None:
            self._on_message(entry)
        return entry
