"""Tests voor YAML-import en -export van taken."""

from __future__ import annotations

import pytest
import yaml

from hems.core.tasks import TEMPLATES, Port, Task
from hems.core.tasks.yaml_io import (
    TaskYamlError,
    task_to_dict,
    task_to_yaml,
    tasks_from_yaml,
    tasks_to_yaml,
)


def test_roundtrip_all_templates() -> None:
    tasks = [template.task for template in TEMPLATES]
    text = tasks_to_yaml(tasks)
    restored = tasks_from_yaml(text)
    assert [task.id for task in restored] == [task.id for task in tasks]
    for original, copy in zip(tasks, restored, strict=True):
        assert [(n.id, n.type) for n in copy.nodes] == [(n.id, n.type) for n in original.nodes]
        assert [(e.source, e.port, e.target) for e in copy.edges] == [
            (e.source, e.port, e.target) for e in original.edges
        ]


def test_yaml_quotes_boolean_looking_ports() -> None:
    task = TEMPLATES[0].task
    text = task_to_yaml(task)
    assert "port: 'true'" in text
    restored = tasks_from_yaml(text)
    assert restored[0].edges[0].port is Port.TRUE


def test_unquoted_yaml_boolean_ports_are_accepted() -> None:
    text = """
version: 1
tasks:
  - id: bool_poorten
    name: Boolean poorten
    kind: policy
    nodes:
      - {id: c1, type: ev_connected}
      - {id: a1, type: ev_pause}
      - {id: c2, type: ev_charging}
      - {id: a2, type: battery_hold}
    edges:
      - {source: c1, port: true, target: a1}
      - {source: c1, port: false, target: c2}
      - {source: c2, port: true, target: a2}
"""
    tasks = tasks_from_yaml(text)
    assert tasks[0].edges[0].port is Port.TRUE
    assert tasks[0].edges[1].port is Port.FALSE


def test_nodes_without_positions_get_a_layout() -> None:
    text = """
version: 1
tasks:
  - id: zonder_positie
    name: Zonder positie
    kind: policy
    nodes:
      - {id: c1, type: ev_connected}
      - {id: a1, type: ev_pause}
    edges:
      - {source: c1, port: 'true', target: a1}
"""
    tasks = tasks_from_yaml(text)
    assert tasks[0].nodes[0].x > 0
    assert tasks[0].nodes[1].x > tasks[0].nodes[0].x


def test_single_task_and_plain_list_are_accepted() -> None:
    task = TEMPLATES[0].task
    single = task_to_yaml(task)
    assert len(tasks_from_yaml(single)) == 1
    plain_list = yaml.safe_dump([task_to_dict(task)], sort_keys=False)
    assert tasks_from_yaml(plain_list)[0].id == task.id


def test_invalid_yaml_and_version_raise() -> None:
    with pytest.raises(TaskYamlError, match="leeg"):
        tasks_from_yaml("   ")
    with pytest.raises(TaskYamlError, match="niet worden gelezen"):
        tasks_from_yaml("tasks: [")
    with pytest.raises(TaskYamlError, match="versie"):
        tasks_from_yaml("version: 2\ntasks: []")


def test_duplicate_task_id_raises() -> None:
    yaml_text = """
version: 1
tasks:
  - id: dubbel
    name: Een
    kind: policy
    nodes: [{id: c1, type: ev_connected}, {id: a1, type: ev_pause}]
    edges: [{source: c1, port: 'true', target: a1}]
  - id: dubbel
    name: Twee
    kind: policy
    nodes: [{id: c1, type: ev_connected}, {id: a1, type: ev_pause}]
    edges: [{source: c1, port: 'true', target: a1}]
"""
    with pytest.raises(TaskYamlError, match="Dubbele taak-id"):
        tasks_from_yaml(yaml_text)


def test_invalid_task_content_reports_location() -> None:
    yaml_text = """
version: 1
tasks:
  - id: stuk
    name: Stuk
    kind: policy
    nodes: [{id: c1, type: ev_connected}]
    edges: []
"""
    with pytest.raises(TaskYamlError, match="ongeldig"):
        tasks_from_yaml(yaml_text)


def test_task_with_unknown_field_is_rejected() -> None:
    data = TEMPLATES[0].task.model_dump(mode="json")
    data["onbekend"] = True
    with pytest.raises(TaskYamlError, match="ongeldig"):
        tasks_from_yaml("version: 1\ntasks:\n" + yaml.safe_dump([data]))


def test_export_is_valid_task_payload() -> None:
    task = TEMPLATES[0].task
    text = task_to_yaml(task)
    restored = tasks_from_yaml(text)[0]
    assert isinstance(restored, Task)
    assert restored.kind is task.kind
    assert restored.priority == task.priority
