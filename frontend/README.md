# Story2Data – frontend (React + Vite + TypeScript)

Vlastník: David. Zadání: `../docs/tasks/03_david_ui.md`.

```bash
npm install
cp .env.example .env.local     # VITE_USE_MOCK=1 = bez backendu, nad src/mocks
npm run dev                    # http://localhost:5173, /api se proxuje na :8000
npm run build                  # musí projít před každým PR
```

Stack: React 19, Mantine (komponenty), TanStack Query (načítání dat), React Router, Recharts (grafy),
React Flow `@xyflow/react` (ER diagram).

- `src/api/types.ts` – typy podle kontraktu (měnit spolu s `story2data/api/main.py` a `docs/CONTRACT.md` §7)
- `src/api/client.ts` – jediné místo s `fetch`; přepíná mock / backend
- `src/mocks/` – mock data se stejnými tvary
- `src/pages/` – 5 obrazovek, `src/components/` – sdílené komponenty (grafy, karty, ER)
