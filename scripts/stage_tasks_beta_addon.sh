#!/usr/bin/env bash
# Stage de beta/tasks-branch als aparte lokale Home Assistant add-on.
#
# Gebruik:
#   scripts/stage_tasks_beta_addon.sh
#   scripts/stage_tasks_beta_addon.sh /addons/kd_energy_control_tasks_beta
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${1:-$ROOT/dist/kd_energy_control_tasks_beta}"
PYTHON="${PYTHON:-$ROOT/.venv/bin/python}"

"$ROOT/scripts/stage_ha_app.sh" "$TARGET"

"$PYTHON" - "$TARGET/config.yaml" <<'PY'
from pathlib import Path
import sys
import yaml

path = Path(sys.argv[1])
config = yaml.safe_load(path.read_text(encoding="utf-8"))
config.update(
    {
        "name": "KD Energy Control Tasks (Beta)",
        "slug": "kd_energy_control_tasks_beta",
        "description": (
            "Beta/testversie van KD Energy Control met Taken: zelf beleid- en "
            "gebeurtenistaken samenstellen. Draait naast de productie-add-on met "
            "eigen data en een eigen Ingress-paneel."
        ),
        "url": "https://github.com/boronz/KD-Energy-Control/tree/beta/tasks",
        "panel_title": "KD Energy Tasks",
        "panel_icon": "mdi:home-lightning-bolt-outline",
        "boot": "manual",
    }
)
config["options"]["safe_mode"] = True
config["ports"] = {}
config.pop("ports_description", None)
path.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
PY

echo "Taken-beta add-on gestaged in: $TARGET"
echo "Kopieer deze map naar /addons op Home Assistant OS."
