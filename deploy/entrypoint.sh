#!/bin/sh
set -e
mkdir -p "$S2D_RUNS_DIR"

# Při prvním startu (prázdný volume) dogeneruj na pozadí demo běh a slepou sadu pro Agenta,
# ať API naběhne hned a stránky mají co ukázat.
if [ ! -f "$S2D_RUNS_DIR/.seeded" ]; then
  (
    python scripts/run_scenario.py contracts/examples/supplier_delay.json \
      && python scripts/make_blind_set.py \
      && touch "$S2D_RUNS_DIR/.seeded"
  ) > "$S2D_RUNS_DIR/seed.log" 2>&1 &
fi

# Generování velké firmy drží GIL i minuty -> bez delšího healthchecku supervisor worker zabije.
exec uvicorn story2data.api.main:app --host 0.0.0.0 --port 8000 --workers 2 --timeout-worker-healthcheck 600 --proxy-headers
