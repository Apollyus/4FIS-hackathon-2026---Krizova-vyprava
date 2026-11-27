"""CLI: pár vět -> celý dataset.
    python scripts/story.py "Síť 20 prodejen v 5 regionech, data za rok 2025. Od května dodavatel mléčných výrobků dodává pozdě."
    python scripts/story.py --dry "…"     # jen ukáže scénář, nic nespouští
Vlastník: Vojta."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # kořen repa na sys.path

from story2data.story import generate, scenario_from_story

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    text = " ".join(args)
    if "--dry" in sys.argv:
        print(json.dumps(scenario_from_story(text).model_dump(mode="json"), ensure_ascii=False, indent=2))
        sys.exit(0)
    sc, res = generate(text, force="--force" in sys.argv)
    c, i = sc.company, sc.interpretation
    print(f"Firma: {c.name} · {c.n_regions} regionů · {c.n_stores} prodejen · {c.n_suppliers} dodavatelů · "
          f"{sc.period.start} + {sc.period.days} dní · obtížnost {sc.difficulty}")
    print(f"Interpretace: {i.status}" + (f" · nepodporováno: {i.unsupported_parts}" if i.unsupported_parts else ""))
    for e in sc.events:
        print(f"  {e.event_id} {e.type} ({e.role}) od dne {e.start_day}, náběh {e.ramp_days} d: {e.params}")
    for n in i.notes:
        print(f"  · {n}")
    ok = sum(c.passed for c in res.checks)
    print(f"Run: {res.run_id} · {ok}/{len(res.checks)} kontrol OK · {res.timings.get('total', 0):.1f} s")
    print(f"Dataset: {res.dataset_path}")
