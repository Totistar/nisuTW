#!/usr/bin/env bash
# Nisu · repaso (latido). Genera un parte con correo no leído + agenda hoy/mañana.
# Pensado para el crontab DEL SISTEMA (sobrevive a reinicios). Solo lectura.
set -uo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$DIR/.repaso"
mkdir -p "$OUT"
PARTE="$OUT/parte.txt"
TS="$(TZ=Europe/Madrid date '+%Y-%m-%d %H:%M')"

{
  echo "ÚLTIMO PARTE: $TS (Europe/Madrid)"
  echo
  echo "===== CORREO (no leídos) ====="
  python3 "$DIR/scripts/leer_correo.py" --no-leidos -n 10 2>&1 || echo "(error leyendo correo)"
  echo
  echo "===== AGENDA (hoy y mañana) ====="
  python3 "$DIR/scripts/leer_agenda.py" 2>&1 || echo "(error leyendo agenda)"
} > "$PARTE.tmp" && mv "$PARTE.tmp" "$PARTE"

echo "[$TS] parte generado" >> "$OUT/repaso.log"
