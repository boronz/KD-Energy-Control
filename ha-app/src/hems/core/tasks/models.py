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


class Task(DomainModel):
    """Eén door de gebruiker samengestelde taak."""

    id: str
    name: str
    description: str = ""
    kind: TaskKind = TaskKind.POLICY
    enabled: bool = True
    #: Hogere prioriteit wint bij tegenstrijdige standen. Grenzen stapelen.
    priority: int = 50
    triggers: list[TaskCard] = Field(default_factory=list)
    conditions: list[TaskCard] = Field(default_factory=list)
    actions: list[TaskCard] = Field(default_factory=list)
    #: Minimale tijd tussen twee gebeurtenissen van dezelfde taak.
    cooldown_s: float = 0.0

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
        cards = [*self.triggers, *self.conditions, *self.actions]
        if not cards:
            raise ValueError("een taak heeft minimaal één kaart nodig")
        ids = [card.id for card in cards]
        if len(ids) != len(set(ids)):
            raise ValueError("kaart-id's moeten uniek zijn binnen een taak")
        if len(self.actions) > 8:
            raise ValueError("een taak mag maximaal 8 acties hebben")
        if not self.actions:
            raise ValueError("een taak heeft minimaal één actie nodig")
        if self.kind is TaskKind.EVENT:
            if len(self.triggers) != 1:
                raise ValueError("een gebeurtenistaak heeft precies één 'Als'-kaart nodig")
        elif self.triggers:
            raise ValueError("een beleidstaak gebruikt geen 'Als'-kaart; gebruik voorwaarden")
        if any(card.negate for card in [*self.triggers, *self.actions]):
            raise ValueError("alleen voorwaarden kunnen omgekeerd worden")
        if any(card.for_s is not None for card in [*self.triggers, *self.actions]):
            raise ValueError("alleen voorwaarden ondersteunen een minimale duur")
        return self

    @property
    def card_ids(self) -> list[str]:
        return [card.id for card in [*self.triggers, *self.conditions, *self.actions]]

    def card(self, card_id: str) -> TaskCard | None:
        return next(
            (card for card in [*self.triggers, *self.conditions, *self.actions] if card.id == card_id),
            None,
        )


__all__ = [
    "CardEffect",
    "CardKind",
    "Task",
    "TaskCard",
    "TaskKind",
]
