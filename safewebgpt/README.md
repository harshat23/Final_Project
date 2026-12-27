# SafeWebGPT

A verified LLM-based system for context-aware web accessibility repair and regression detection.

It scans a website with axe-core, asks an LLM for several repairs, tests each one in a private copy of the page, ranks them, and lets a person approve the safest. The live website is never changed.

## Run it on Windows

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it.
2. Open PowerShell in this folder and run `docker compose up --build`. The first run takes a while and needs about 5 GB of disk space.
3. Open <http://localhost:8000> and create an account. It is stored only in your own database.
4. Add a project with the address `http://localhost:8000/demo/index.html` and click **Scan website**.

Stop it with Ctrl+C. Your data stays. `docker compose down -v` deletes all data.

## Connect a real LLM

The project starts in **demo mode**: repairs come from fixed rules, some of them faulty on purpose, so you can see the validator block them. Demo results are not AI results.

1. Copy `.env.example` to `.env`.
2. Create an API key in the [Claude Console](https://platform.claude.com/) and put it after `ANTHROPIC_API_KEY=`. Use of the API is paid.
3. Set `LLM_PROVIDER=claude`, then run `docker compose up` again.

The default model, `claude-opus-5-6`, needs 30-day data retention on the API account. If the model declines a request, the API may answer with another Claude model, and the result page shows which one. To use a different LLM, add a class with a `generate` method in `backend/app/pipeline/llm.py`.

## Where each part of the presentation is

| Presentation | Code |
| --- | --- |
| 1. User and project management | `backend/app/auth.py`, `backend/app/main.py` |
| 2. Website crawler | `backend/app/pipeline/crawler.py`, `browser.py` |
| 3. Accessibility detector | `run_axe` in `browser.py`, `prioritise` in `crawler.py` |
| 4. Context extractor | `context.py` |
| 5. LLM repair engine | `llm.py` |
| 6. Repair sandbox | `sandbox.py` |
| 7. Independent validator | `validator.py` |
| 8. Candidate ranking | `ranking.py` |
| 9. Human approval | `decide` in `main.py`, `frontend/src/pages/Violation.tsx` |
| 10. Reports and history | `report`, `history` and `export_page` in `main.py` |
| AI layer V1: pretrained LLM with structured prompts | `llm.py` |
| AI layer V2: optional WCAG / ARIA retrieval | `knowledge.py`, turned on with `RAG_ENABLED=true` |
| AI layer V3: optional LoRA / QLoRA fine-tuning | Not included. It needs a GPU and a set of checked repairs, which `candidates.csv` can become |
| Evaluation plan | `backend/evaluation/run.py` |

![Architecture](docs/architecture.png)

## How a repair is judged

A repair is **blocked** if the original problem remains, a new accessibility problem or runtime error appears, a control behaves differently, visible text disappears, or the DOM becomes invalid. Otherwise it gets a score out of 100 (weights in `ranking.py`). Repairs that change wording always need a person's review, because a tool cannot tell whether a description is true.

The untouched page is measured twice. Controls that behave differently between those two runs are not used to judge a repair.

## Run the evaluation

With the app running: `docker compose exec app python -m evaluation.run`

It compares the four approaches and shows the result on the Evaluation page. Before using the numbers in a report:

- Set `LLM_PROVIDER=claude`. Demo numbers are not research results.
- Add real pages to `backend/evaluation/pages.txt` and rebuild. The four demo pages are too few.
- The validator both filters and judges the repairs, so regressions for the validated approaches are zero by design. Copy `candidates.csv` out with `docker compose cp app:/app/data/evaluation/candidates.csv .` and fill in `correct_by_hand` for a sample, to measure what the validator misses.

## Run the tests

```
docker compose exec db createdb -U safewebgpt safewebgpt_test
docker compose run --rm -e DATABASE_URL=postgresql+psycopg://safewebgpt:safewebgpt@db:5432/safewebgpt_test app python -m pytest
```

## Work on the code without rebuilding

Run `docker compose up --build` for the backend, then `npm install` and `npm run dev` in `frontend`, and open <http://localhost:5173>. This needs Node.js 22.

## Limits

- axe-core finds only part of all accessibility problems. A clean result is not proof of WCAG conformance.
- Pages behind a login are not scanned. Elements inside frames or shadow DOM are detected but not repaired.
- Functions are tested one control at a time, up to 30 per page. Longer tasks, such as a full checkout, are not.
- Some elements are created by a page's JavaScript. Their repairs are tested, but you must copy them into your scripts yourself.
- Emails, phone numbers, field values and long codes are hidden from the LLM. People's names are not.
- Run it on your own computer. Before putting it on the internet, add HTTPS, sign-in limits and a network rule that blocks private addresses.
- Only scan websites that you own or have permission to test.

axe-core is included under the Mozilla Public License 2.0 (`backend/app/vendor/axe-core-LICENSE`).
