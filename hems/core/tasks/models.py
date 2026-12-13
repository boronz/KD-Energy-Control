"""Modellen voor door de gebruiker samengestelde taken.

Een taak is een kleine, declaratieve regel die de gebruiker in de webinterface
samenstelt uit kaarten. Er zijn twee soorten:

* ``policy``  — een doorlopend beleid: zolang alle voorwaarden gelden, wordt de
  actie aangehouden. Vervalt de voorwaarde, dan vervalt de actie automatisch.
* ``event``   — een gebeurtenis: één ``Als``-kaart, eventueel voorwaarden, en
  acties die één keer worden uitgevoerd.

De modellen zijn puur data: geen I/O, geen tijd, geen hardware. De compiler en
runtime zitten in :mod:`hems.core.tasks.compile` en
:mod:`hems.core.tasks.runtime`.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from pydantic import Field, field_validator, model_validator

from ..domain import DomainModel

_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_CARD_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


class TaskKind(StrEnum):
    """Soort taak: doorlopend beleid of eenmalige gebeurtenis."""

    POLICY = "policy"
    EVENT = "event"


class CardKind(StrEnum):
    TRIGGER = "trigger"
    CONDITION = "condition"
    ACTION = "action"


class CardEffect(StrEnum):
    """Hoe een actiekaart doorwerkt."""

    #: Eenmalige opdracht (melding, stekker schakelen).
    EVENT = "event"
    #: Aangehouden zolang de taak matcht (EV-stroom, accu-hold, warmtepomp).
    SUSTAINED = "sustained"
    #: Randvoorwaarde voor de volgende planner-solve.
    PLANNER = "planner"


class TaskCard(DomainModel):
    """Eén kaart in een taak."""

    id: str
    type: str
    args: dict[str, Any] = Field(default_factory=dict)
    #: Minimale tijd dat een voorwaarde aaneengesloten moet gelden.
    for_s: float | None = None
    #: Keer een voorwaarde om ("niet ...").
    negate: bool = False

    @field_validator("id")
    @classmethod
    def _card_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not _CARD_ID.match(cleaned):
            raise ValueError("kaart-id moet beginnen met een letter of cijfer en alleen a-z, 0-9, _ en - bevatten")
        return cleaned

    @field_validator("type")
    @classmethod
    def _card_type(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("kaarttype ontbreekt")
        return cleaned

    @field_validator("for_s")
    @classmethod
    def _for_s(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not 0.0 <= float(value) <= 86400.0:
            raise ValueError("for_s moet tussen 0 en 86400 seconden liggen")
        return float(value)


class Port(StrEnum):
    """Uitgang van een kaart in de graaf."""

    NEXT = "next"
    TRUE = "true"
    FALSE = "false"
    ERROR = "error"


class TaskNode(TaskCard):
    """Kaart op het canvas, inclusief positie."""

    x: float = 0.0
    y: float = 0.0

    @field_validator("x")
    @classmethod
    def _x(cls, value: float) -> float:
        return max(0.0, min(14000.0, float(value)))

    @field_validator("y")
    @classmethod
    def _y(cls, value: float) -> float:
        return max(0.0, min(4000.0, float(value)))


class TaskEdge(DomainModel):
    """Gerichte verbinding tussen twee kaarten."""

    source: str
    port: Port
    target: str

    @field_validator("port", mode="before")
    @classmethod
    def _port_from_yaml(cls, value: Any) -> Any:
        # YAML leest een onbewaakte `true`/`false` als boolean. We accepteren
        # dat, zodat een handgeschreven YAML-bestand niet stilletjes stukgaat.
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, str):
            return value.strip().lower()
        return value


def _card_dict(card: Any) -> dict[str, Any]:
    if isinstance(card, dict):
        return dict(card)
    if hasattr(card, "model_dump"):
        return card.model_dump()
    return dict(card)


def _linear_graph(
    triggers: list[Any],
    conditions: list[Any],
    actions: list[Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Zet het oude kolommenmodel om naar een lineaire graaf."""
    chain: list[tuple[str, dict[str, Any], str]] = []
    if triggers:
        chain.append(("trigger", _card_dict(triggers[0]), "next"))
    for card in conditions:
        chain.append(("condition", _card_dict(card), "true"))
    for card in actions:
        chain.append(("action", _card_dict(card), "next"))
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    for index, (_kind, card, _port) in enumerate(chain):
        node = dict(card)
        node["x"] = 340.0 + float(index) * 280.0
        node["y"] = 120.0
        nodes.append(node)
    for index in range(len(chain) - 1):
        _source_kind, source_card, port = chain[index]
        target_card = chain[index + 1][1]
        edges.append(
            {
                "source": str(source_card.get("id", "")),
                "port": port,
                "target": str(target_card.get("id", "")),
            }
        )
    return nodes, edges


class Task(DomainModel):
    """Eén door de gebruiker samengestelde taak als graaf."""

    id: str
    name: str
    description: str = ""
    kind: TaskKind = TaskKind.POLICY
    enabled: bool = True
    #: Ook uitvoeren als de planner op "uit" staat. Standaard uit: zonder
    #: planning doet een taak niets, tenzij de gebruiker dat expliciet kiest.
    run_without_planner: bool = False
    #: Hogere prioriteit wint bij tegenstrijdige standen. Grenzen stapelen.
    priority: int = 50
    nodes: list[TaskNode] = Field(default_factory=list)
    edges: list[TaskEdge] = Field(default_factory=list)
    #: Minimale tijd tussen twee gebeurtenissen van dezelfde taak.
    cooldown_s: float = 0.0

    @model_validator(mode="before")
    @classmethod
    def _migrate_columns(cls, data: Any) -> Any:
        """Migreer het oude kolommenmodel naar een graaf.

        Bestaande back-ups en tests gebruiken ``triggers``, ``conditions`` en
        ``actions``. Die worden een lineaire keten; de gebruiker kan daarna
        vertakkingen toevoegen op het canvas.
        """
        if not isinstance(data, dict):
            return data
        if "nodes" in data:
            # Een graafconfiguratie mag geen oude kolommen meer bevatten.
            cleaned = dict(data)
            for key in ("triggers", "conditions", "actions"):
                cleaned.pop(key, None)
            return cleaned
        if not any(key in data for key in ("triggers", "conditions", "actions")):
            return data
        migrated = dict(data)
        if len(migrated.get("triggers") or []) > 1:
            raise ValueError("een gebeurtenistaak heeft precies één 'Als'-kaart nodig")
        nodes, edges = _linear_graph(
            list(migrated.pop("triggers", []) or []),
            list(migrated.pop("conditions", []) or []),
            list(migrated.pop("actions", []) or []),
        )
        migrated["nodes"] = nodes
        migrated["edges"] = edges
        return migrated

    @classmethod
    def from_columns(
        cls,
        *,
        id: str,
        name: str,
        description: str = "",
        kind: TaskKind = TaskKind.POLICY,
        enabled: bool = True,
        priority: int = 50,
        triggers: list[TaskCard] | None = None,
        conditions: list[TaskCard] | None = None,
        actions: list[TaskCard] | None = None,
        cooldown_s: float = 0.0,
    ) -> Task:
        """Bouw een lineaire taak vanuit het oude kolommenmodel."""
        return cls.model_validate(
            {
                "id": id,
                "name": name,
                "description": description,
                "kind": kind,
                "enabled": enabled,
                "priority": priority,
                "triggers": triggers or [],
                "conditions": conditions or [],
                "actions": actions or [],
                "cooldown_s": cooldown_s,
            }
        )

    @field_validator("id")
    @classmethod
    def _task_id(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _SLUG.match(cleaned):
            raise ValueError("taak-id moet 1-40 tekens bevatten: a-z, 0-9, _ of -")
        return cleaned

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("naam mag niet leeg zijn")
        if len(cleaned) > 80:
            raise ValueError("naam mag maximaal 80 tekens bevatten")
        return cleaned

    @field_validator("description")
    @classmethod
    def _description(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) > 300:
            raise ValueError("omschrijving mag maximaal 300 tekens bevatten")
        return cleaned

    @field_validator("priority")
    @classmethod
    def _priority(cls, value: int) -> int:
        if not 0 <= int(value) <= 100:
            raise ValueError("prioriteit moet tussen 0 en 100 liggen")
        return int(value)

    @field_validator("cooldown_s")
    @classmethod
    def _cooldown(cls, value: float) -> float:
        if not 0.0 <= float(value) <= 3600.0:
            raise ValueError("cooldown moet tussen 0 en 3600 seconden liggen")
        return float(value)

    @model_validator(mode="after")
    def _structure(self) -> Task:
        if not self.nodes:
            raise ValueError("een taak heeft minimaal één kaart nodig")
        if len(self.nodes) > 40:
            raise ValueError("een taak mag maximaal 40 kaarten hebben")
        ids = [node.id for node in self.nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("kaart-id's moeten uniek zijn binnen een taak")
        by_id = {node.id: node for node in self.nodes}
        incoming: dict[str, int] = {node.id: 0 for node in self.nodes}
        outgoing: dict[tuple[str, Port], int] = {}
        for edge in self.edges:
            if edge.source not in by_id or edge.target not in by_id:
                raise ValueError("verbinding verwijst naar een onbekende kaart")
            if edge.source == edge.target:
                raise ValueError("een kaart kan niet naar zichzelf verwijzen")
            incoming[edge.target] += 1
            key = (edge.source, edge.port)
            outgoing[key] = outgoing.get(key, 0) + 1
        if any(count > 1 for count in incoming.values()):
            raise ValueError("een kaart kan maar één inkomende verbinding hebben")
        if any(count > 1 for count in outgoing.values()):
            raise ValueError("een uitgang kan maar naar één kaart wijzen")

        triggers = [node for node in self.nodes if _node_role(node) == "trigger"]
        actions = [node for node in self.nodes if _node_role(node) == "action"]
        if not actions:
            raise ValueError("een taak heeft minimaal één actie nodig")
        if len(actions) > 20:
            raise ValueError("een taak mag maximaal 20 acties hebben")
        if self.kind is TaskKind.EVENT:
            if len(triggers) != 1:
                raise ValueError("een gebeurtenistaak heeft precies één 'Als'-kaart nodig")
            if incoming[triggers[0].id] != 0:
                raise ValueError("de 'Als'-kaart kan geen inkomende verbinding hebben")
            extra_roots = [
                item.id
                for item in self.nodes
                if incoming[item.id] == 0 and item.id != triggers[0].id
            ]
            if extra_roots:
                raise ValueError(
                    "een gebeurtenistaak mag alleen vanaf de 'Als'-kaart starten; "
                    f"losse kaarten: {', '.join(extra_roots)}"
                )
        elif triggers:
            raise ValueError("een beleidstaak gebruikt geen 'Als'-kaart; gebruik voorwaarden")
        if any(node.negate for node in self.nodes if _node_role(node) != "condition"):
            raise ValueError("alleen voorwaarden kunnen omgekeerd worden")
        if any(node.for_s is not None for node in self.nodes if _node_role(node) != "condition"):
            raise ValueError("alleen voorwaarden ondersteunen een minimale duur")

        # Bereikbaarheid: elke kaart moet vanuit een startpunt te bereiken zijn.
        roots = [node.id for node in self.nodes if incoming[node.id] == 0]
        adjacency: dict[str, list[str]] = {node_id: [] for node_id in by_id}
        for edge in self.edges:
            adjacency[edge.source].append(edge.target)
        reachable: set[str] = set()
        stack = list(roots)
        while stack:
            node_id = stack.pop()
            if node_id in reachable:
                continue
            reachable.add(node_id)
            stack.extend(adjacency[node_id])
        missing = [node.id for node in self.nodes if node.id not in reachable]
        if missing:
            raise ValueError(f"kaarten niet bereikbaar vanaf de start: {', '.join(missing)}")
        return self

    @property
    def card_ids(self) -> list[str]:
        return [node.id for node in self.nodes]

    def card(self, card_id: str) -> TaskNode | None:
        return next((node for node in self.nodes if node.id == card_id), None)

    def node(self, node_id: str) -> TaskNode | None:
        return self.card(node_id)

    @property
    def roots(self) -> list[TaskNode]:
        targets = {edge.target for edge in self.edges}
        roots = [node for node in self.nodes if node.id not in targets]
        return sorted(roots, key=lambda node: (node.x, node.y, node.id))

    def outgoing(self, node_id: str, port: Port) -> TaskNode | None:
        edge = next(
            (item for item in self.edges if item.source == node_id and item.port is port),
            None,
        )
        return self.card(edge.target) if edge is not None else None

    def trigger_node(self) -> TaskNode | None:
        return next((node for node in self.nodes if _node_role(node) == "trigger"), None)


def _node_role(node: TaskNode) -> str:
    """Rol van een kaart, afgeleid van het kaarttype via de catalogus."""
    from .cards import get_card

    spec = get_card(node.type)
    if spec is None:
        return "unknown"
    return spec.kind.value


__all__ = [
    "CardEffect",
    "CardKind",
    "Port",
    "Task",
    "TaskCard",
    "TaskEdge",
    "TaskKind",
    "TaskNode",
]
