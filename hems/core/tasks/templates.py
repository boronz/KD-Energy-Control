"""Ingebouwde taaksjablonen.

Sjablonen zijn content, geen code: de gebruiker voegt ze toe en kan ze daarna
vrij aanpassen. Ze maken de eerste stap klein zonder nieuwe engine-logica.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import Task, TaskCard, TaskKind

_ALL_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@dataclass(frozen=True, slots=True)
class TaskTemplate:
    id: str
    name: str
    description: str
    task: Task


def _template(task: Task) -> TaskTemplate:
    return TaskTemplate(
        id=task.id.removeprefix("template_"),
        name=task.name,
        description=task.description,
        task=task,
    )


TEMPLATES: list[TaskTemplate] = [
    _template(
        Task.from_columns(
            id="template_geen_accu_voor_ev",
            name="Geen accu naar de auto bij dure stroom",
            description=(
                "Zolang de auto op snel laden staat en de stroom duur is, mag de accu "
                "de auto niet ondersteunen. De accu mag het huis wel blijven voeden."
            ),
            kind=TaskKind.POLICY,
            priority=60,
            conditions=[
                TaskCard(id="c1", type="ev_connected"),
                TaskCard(id="c2", type="ev_mode_is", args={"mode": "fast"}),
                TaskCard(
                    id="c3",
                    type="price_is_above",
                    args={"ct": 22, "price_kind": "import"},
                    for_s=300,
                ),
            ],
            actions=[TaskCard(id="a1", type="ev_battery_support", args={"allowed": "no"})],
        )
    ),
    _template(
        Task.from_columns(
            id="template_pauze_bij_piekprijs",
            name="Auto pauzeren boven 30 ct",
            description="Pauzeer een lopende laadsessie zolang de stroom boven 30 ct/kWh blijft.",
            kind=TaskKind.POLICY,
            priority=55,
            conditions=[
                TaskCard(id="c1", type="ev_charging"),
                TaskCard(
                    id="c2",
                    type="price_is_above",
                    args={"ct": 30, "price_kind": "import"},
                    for_s=300,
                ),
            ],
            actions=[TaskCard(id="a1", type="ev_pause")],
        )
    ),
    _template(
        Task.from_columns(
            id="template_nachtladen_accu",
            name="Accu laden in goedkope nacht",
            description=(
                "Laad de accu van het net tussen 23:00 en 06:00 wanneer de prijs onder "
                "15 ct/kWh zakt. Netladen moet in de installatie zijn aangezet."
            ),
            kind=TaskKind.POLICY,
            priority=40,
            conditions=[
                TaskCard(
                    id="c1",
                    type="time_window",
                    args={"start": "23:00", "end": "06:00", "days": _ALL_DAYS},
                ),
                TaskCard(
                    id="c2",
                    type="price_is_below",
                    args={"ct": 15, "price_kind": "import"},
                ),
                TaskCard(id="c3", type="battery_soc_below", args={"pct": 90}),
            ],
            actions=[
                TaskCard(id="a1", type="battery_grid_charge", args={"allowed": "yes"}),
                TaskCard(id="a2", type="battery_max_charge_price", args={"ct": 15}),
            ],
        )
    ),
    _template(
        Task.from_columns(
            id="template_avondreserve",
            name="Avondreserve voor de accu",
            description=(
                "Houd tussen 17:00 en 21:00 minimaal 30% in de accu. De planner mag "
                "de accu in die periode niet leegtrekken voor de auto of het huis."
            ),
            kind=TaskKind.POLICY,
            priority=50,
            conditions=[
                TaskCard(
                    id="c1",
                    type="time_window",
                    args={"start": "17:00", "end": "21:00", "days": _ALL_DAYS},
                ),
                TaskCard(id="c2", type="battery_soc_below", args={"pct": 35}),
            ],
            actions=[
                TaskCard(
                    id="a1",
                    type="battery_reserve_until",
                    args={"pct": 30, "time": "21:00"},
                )
            ],
        )
    ),
    _template(
        Task.from_columns(
            id="template_vertrek_melding",
            name="Melding als de auto niet op tijd vol is",
            description=(
                "Stuur elke ochtend om 06:30 een melding als de auto nog niet op 80% "
                "zit en de planning nu niet laadt."
            ),
            kind=TaskKind.EVENT,
            priority=50,
            triggers=[TaskCard(id="t1", type="schedule_daily", args={"time": "06:30"})],
            conditions=[
                TaskCard(id="c1", type="ev_connected"),
                TaskCard(id="c2", type="ev_soc_below", args={"pct": 80}),
                TaskCard(id="c3", type="plan_says", args={"state": "ev_idle"}),
            ],
            actions=[
                TaskCard(
                    id="a1",
                    type="notify",
                    args={
                        "message": "De auto is nog niet op 80% en de planning laadt nu niet.",
                        "level": "warning",
                    },
                )
            ],
        )
    ),
]

TEMPLATE_BY_ID: dict[str, TaskTemplate] = {template.id: template for template in TEMPLATES}


def template_payload() -> list[dict[str, object]]:
    return [
        {
            "id": template.id,
            "name": template.name,
            "description": template.description,
            "task": template.task.model_dump(mode="json"),
        }
        for template in TEMPLATES
    ]


__all__ = ["TEMPLATES", "TEMPLATE_BY_ID", "TaskTemplate", "template_payload"]
