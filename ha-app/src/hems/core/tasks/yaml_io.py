"""YAML import en export voor taken.

YAML is een uitwisselformaat, geen tweede bron van waarheid: de app leest het
in, valideert het met hetzelfde pydantic-model als de API en schrijft daarna
weer JSON in de configuratie.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable
from typing import Any

import yaml
from pydantic import ValidationError

from .models import Task, TaskNode

YAML_VERSION = 1
MAX_YAML_BYTES = 1_000_000
MAX_TASKS = 200


class TaskYamlError(ValueError):
    """Het YAML-bestand is onleesbaar of bevat ongeldige taken."""


def _number(value: float) -> int | float:
    rounded = round(float(value), 1)
    return int(rounded) if rounded.is_integer() else rounded


def task_to_dict(task: Task) -> dict[str, Any]:
    """Zet één taak om naar een leesbaar YAML-dict."""
    nodes: list[dict[str, Any]] = []
    for node in task.nodes:
        item: dict[str, Any] = {
            "id": node.id,
            "type": node.type,
            "x": _number(node.x),
            "y": _number(node.y),
        }
        if node.args:
            item["args"] = dict(node.args)
        if node.for_s is not None:
            item["for_s"] = _number(node.for_s)
        if node.negate:
            item["negate"] = True
        nodes.append(item)
    edges = [
        {"source": edge.source, "port": edge.port.value, "target": edge.target}
        for edge in task.edges
    ]
    data: dict[str, Any] = {"id": task.id, "name": task.name}
    if task.description:
        data["description"] = task.description
    data.update(
        {
            "kind": task.kind.value,
            "enabled": task.enabled,
            "priority": task.priority,
        }
    )
    if task.cooldown_s:
        data["cooldown_s"] = task.cooldown_s
    data["nodes"] = nodes
    data["edges"] = edges
    return data


def tasks_to_yaml(tasks: Iterable[Task]) -> str:
    """Serialiseer taken naar YAML met een korte gebruikshandleiding."""
    payload = {
        "version": YAML_VERSION,
        "tasks": [task_to_dict(task) for task in tasks],
    }
    body = yaml.safe_dump(
        payload,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=100,
    )
    header = (
        "# KD Energy Control — taken\n"
        "# Importeer dit bestand via Taken → Importeren.\n"
        "# Poorten zijn 'true', 'false' of 'error'; laat ze desnoods weg.\n"
    )
    return header + body


def _layout(task: Task) -> Task:
    """Geef taken zonder posities een eenvoudige gelaagde layout."""
    incoming = {edge.target for edge in task.edges}
    roots = sorted((node for node in task.nodes if node.id not in incoming), key=lambda node: node.id)
    if not roots:
        return task
    by_id = {node.id: node for node in task.nodes}
    adjacency: dict[str, list[str]] = defaultdict(list)
    for edge in task.edges:
        adjacency[edge.source].append(edge.target)
    depth: dict[str, int] = {node.id: 0 for node in roots}
    queue = deque(roots)
    guard = 0
    while queue and guard < len(task.nodes) * len(task.nodes) + 10:
        guard += 1
        node = queue.popleft()
        for target in adjacency.get(node.id, []):
            candidate = depth[node.id] + 1
            if candidate > depth.get(target, -1):
                depth[target] = candidate
                queue.append(by_id[target])
    by_depth: dict[int, list[TaskNode]] = defaultdict(list)
    for node in task.nodes:
        by_depth[depth.get(node.id, 0)].append(node)
    for level, nodes in sorted(by_depth.items()):
        for index, node in enumerate(nodes):
            node.x = 340.0 + level * 300.0
            node.y = 120.0 + index * 150.0
    return task


def _format_validation(index: int, exc: ValidationError, task_id: str) -> str:
    parts: list[str] = []
    for error in exc.errors()[:5]:
        location = ".".join(str(part) for part in error["loc"])
        parts.append(f"{location}: {error['msg']}")
    suffix = f" ({task_id})" if task_id else ""
    return f"Taak {index}{suffix} is ongeldig: " + "; ".join(parts)


def tasks_from_yaml(text: str) -> list[Task]:
    """Lees en valideer taken uit YAML."""
    if not text or not text.strip():
        raise TaskYamlError("Het YAML-bestand is leeg.")
    if len(text.encode("utf-8")) > MAX_YAML_BYTES:
        raise TaskYamlError("Het YAML-bestand is te groot (maximaal 1 MB).")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" op regel {mark.line + 1}" if mark is not None else ""
        problem = getattr(exc, "problem", None) or str(exc)
        raise TaskYamlError(f"YAML kon niet worden gelezen{where}: {problem}") from exc
    if data is None:
        raise TaskYamlError("Het YAML-bestand is leeg.")
    if isinstance(data, dict) and "tasks" in data:
        version = data.get("version", YAML_VERSION)
        try:
            version_number = int(version)
        except (TypeError, ValueError) as exc:
            raise TaskYamlError(f"Onbekende YAML-versie: {version!r}.") from exc
        if version_number != YAML_VERSION:
            raise TaskYamlError(
                f"YAML-versie {version_number} wordt niet ondersteund; gebruik versie {YAML_VERSION}."
            )
        raw_tasks = data["tasks"]
    elif isinstance(data, dict) and "id" in data:
        raw_tasks = [data]
    elif isinstance(data, list):
        raw_tasks = data
    else:
        raise TaskYamlError("Verwacht een lijst met taken onder 'tasks'.")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise TaskYamlError("Geen taken gevonden in het YAML-bestand.")
    if len(raw_tasks) > MAX_TASKS:
        raise TaskYamlError(f"Maximaal {MAX_TASKS} taken per import.")
    tasks: list[Task] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_tasks, start=1):
        if not isinstance(raw, dict):
            raise TaskYamlError(f"Taak {index} is geen mapping.")
        task_id = str(raw.get("id", ""))
        try:
            task = Task.model_validate(raw)
        except ValidationError as exc:
            raise TaskYamlError(_format_validation(index, exc, task_id)) from exc
        if task.id in seen:
            raise TaskYamlError(f"Dubbele taak-id {task.id!r} in het YAML-bestand.")
        seen.add(task.id)
        if all(node.x == 0.0 and node.y == 0.0 for node in task.nodes):
            task = _layout(task)
        tasks.append(task)
    return tasks


def task_to_yaml(task: Task) -> str:
    return tasks_to_yaml([task])


def export_filename() -> str:
    return "kd-energy-taken.yaml"


__all__ = [
    "MAX_TASKS",
    "MAX_YAML_BYTES",
    "YAML_VERSION",
    "TaskYamlError",
    "export_filename",
    "task_to_dict",
    "task_to_yaml",
    "tasks_from_yaml",
    "tasks_to_yaml",
]
