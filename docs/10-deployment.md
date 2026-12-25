# Deployment

> The Docker stack with PostgreSQL builds, starts and answers in the automatic tests on GitHub (24 December 2026). No scan was analysed there. Nothing is deployed publicly.

## One server with Docker
1. Copy `.env.example` to `.env`. Set `NEO_MASTER_KEY`, `POSTGRES_PASSWORD` and `SITE_ADDRESS`. The file shows how to make a key.
2. Start everything:

```bash
docker compose up -d --build
```

3. Create the first administrator. It asks for a password:

```bash
docker compose run --rm --workdir /srv backend python scripts/bootstrap.py --hospital "Hospital name" --email admin@example.org --name "Site Administrator"
```

4. Open `https://SITE_ADDRESS/`. Check `/api/health`, sign in, and turn on two-step sign-in.

Caddy obtains a certificate for a public domain. For `localhost` it uses its own, so the browser shows a warning.

## Back up three things
The database, the `files` volume, and the master key. Keep the key apart from the other two. Test a restore.

## A web host such as Vercel
Only `frontend/` can run there, with `BACKEND_URL` set to the API address. The API, worker and models need a normal server. For a hospital, keep everything on one local server.

## Low-resource sites
| Setting | Suggestion |
|---|---|
| Processor | 4 cores and 8 GB of memory run one analysis at a time without a GPU. This is an estimate. Measure it on your hardware |
| Network | Host in the hospital. Turn on low-bandwidth mode for remote clinics |
| Power | A stopped analysis returns to the queue after the restart |
| Language model | Leave it off, or run it on a computer with 16 GB of memory |

## Receiving scans from MRI machines (optional)
Off unless `NEO_DICOM_PORT` is set. `scripts/run-backend.sh` turns it on for the simulated machine on the same computer, unless `.env` has its own setting. For another machine, set the four `NEO_DICOM_` values in `.env`. The connection is not encrypted, so use it only inside a protected network. **Tested only with our simulated machine.** With Docker it stays off, and the port is not published.

## Language model (optional)
It words the impression from the measured facts and summarises guideline passages. It never sees a scan and decides nothing. Without it, NEO uses fixed wording.

Tested with [Qwen3-4B-Instruct-2507, 4-bit](https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit) (Apache 2.0, 2.3 GB) and `mlx-lm` 0.32 on an Apple M4.

1. Put the model folder in `../neo-language-model/Qwen3-4B-Instruct-2507-4bit`.
2. Make a separate environment: `python3.12 -m venv ../neo-tools/env`, then `../neo-tools/env/bin/pip install mlx-lm`.
3. Start it **before** the backend:

```bash
scripts/run-language-model.sh
```

`scripts/run-backend.sh` finds it by itself. The model listens to this computer only and runs offline.

On other systems, start any server with an OpenAI-style interface on the same computer and set `NEO_LLM_PROVIDER=openai_compatible`, `NEO_LLM_BASE_URL` and `NEO_LLM_MODEL`. A server on another computer never receives patient facts.

## Upgrade
Back up, pull the new version, then run `docker compose up -d --build`. Migrations run first.

To build a ZIP without private or generated files, run `python scripts/package.py`.
