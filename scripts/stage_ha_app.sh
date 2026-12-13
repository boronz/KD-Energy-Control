#!/usr/bin/env bash
# Kopieer de volledige, self-contained Home Assistant App naar een doelmap.
# Gebruik:
#   scripts/stage_ha_app.sh                 -> dist/kd_energy_control
#   scripts/stage_ha_app.sh /addons/kd_energy_control
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${1:-$ROOT/dist/kd_energy_control}"

# Zorg dat de App-bron actueel is (dit is ook de bron die HA lokaal bouwt).
"$ROOT/scripts/sync_ha_app_src.sh"

mkdir -p "$TARGET"
for item in config.yaml Dockerfile README.md icon.png logo.png src docker .dockerignore; do
  rm -rf "${TARGET:?}/$item"
  cp -a "$ROOT/ha-app/$item" "$TARGET/$item"
done

# Lokaal stagen betekent lokaal bouwen: haal de registry-image-reference weg,
# zodat Supervisor de Dockerfile gebruikt in plaats van de gepubliceerde image.
if grep -q '^image:' "$TARGET/config.yaml"; then
  sed -i '/^image:/d' "$TARGET/config.yaml"
  echo "image-regel verwijderd voor lokale build."
fi

echo "Home Assistant App gestaged in: $TARGET"
echo "Kopieer deze map naar /addons op Home Assistant OS, of voeg de repository toe in de Add-on Store."
