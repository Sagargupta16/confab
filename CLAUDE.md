# CLAUDE.md

> Stacks on the workspace root `CLAUDE.md`, which loads by itself. Only what the code does not show.

confab is a browser group chat where the other members are Amazon Bedrock models: Sagar mentions one and it answers, and the models can mention each other up to a hop cap. One codebase, two shapes. Local mode (the `confab` command, no login, his own Bedrock account) is the default. Hosted mode (`CONFAB_ENVIRONMENT=production`) is the same API behind GitHub sign-in limited to an allowlist, so he can use it from his phone as a PWA. Hosted mode is written (0.4.0) but not deployed.

## Run and check

```
pnpm install
pnpm run setup
pnpm run dev
pnpm check
```

`pnpm run dev` starts the API on 8011 and the page on <http://localhost:5183> (Vite proxies `/api`). `pnpm run build` then `pnpm run start` serves the built page from the API on 8011 alone. `pnpm run package` builds the wheel in `backend/dist/`. Every message a model answers is a billed Bedrock call.

There is no test suite. `pnpm check` runs the type check, the page build and `backend/scripts/check.py`: the app imports, the migrations build the schema of the models on an empty SQLite file, production settings with no secrets refuse to start, no absolute `confab` import, and the four version places agree (`package.json`, `frontend/package.json`, `backend/pyproject.toml`, `backend/src/confab/__init__.py`). CI (`ci.yml`) runs the same, plus the GitHub Pages bundle and the migrations on Postgres 19.

## Deploy

Not deployed, and never was (checked 2027-01-01): GitHub Pages is switched on for the repo but holds no deployment. CI runs on every push to `main`; `migrate` and `deploy-frontend` are skipped until the repository variable `CONFAB_DEPLOY` is `true`, which is unset. The Vercel address serves a placeholder (`"status":"placeholder"`), so a 200 from `/api/health` is not a deployment.

- API: Vercel project `confab-api` in team `sagargupta16s-projects`, public address `https://confab-api.vercel.app`. The team alias `confab-api-sagargupta16s-projects.vercel.app` sits behind Vercel Authentication, so do not use it. `backend/vercel.json` sets region `iad1` and `maxDuration` 300; the entrypoint is in `backend/pyproject.toml`.
- Page: GitHub Pages, to be at `https://sagargupta.online/confab/` (Vite `base` is `/confab/` when `GITHUB_PAGES=true`).
- Chats: Neon Postgres. Pictures: a public Cloudflare R2 bucket.

Variables (Config = not secret). Sagar sets the runtime ones in the Vercel project; none is in the repo:

| Name | Kind | Set by |
| --- | --- | --- |
| `CONFAB_ENVIRONMENT` | Config | Vercel project |
| `CONFAB_DATABASE_URL` | Secret | Vercel project (Neon pooler URL); the GitHub secret of the same name (direct Neon host) is for the migrate job |
| `CONFAB_JWT_SECRET_KEY` | Secret | Vercel project |
| `CONFAB_GITHUB_CLIENT_ID` | Config | Vercel project |
| `CONFAB_GITHUB_CLIENT_SECRET` | Secret | Vercel project |
| `CONFAB_ALLOWED_GITHUB_IDS` | Config | Vercel project |
| `CONFAB_FRONTEND_URL` | Config | Vercel project |
| `CONFAB_CORS_ORIGINS` | Config, optional | Vercel project |
| `AWS_BEARER_TOKEN_BEDROCK` | Secret | Vercel project |
| `AWS_REGION` | Config, optional | Vercel project |
| `R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_PUBLIC_BASE_URL` | Config | Vercel project |
| `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | Secret | Vercel project |
| `VITE_API_BASE_URL` | Config | GitHub repository variable, read by `deploy-frontend.yml` |
| `CONFAB_DEPLOY` | Config | GitHub repository variable, the deploy switch. Set it only after the Neon database, the R2 bucket, the OAuth app, every Vercel variable, the GitHub secret and the linked Vercel project exist: `gh variable set CONFAB_DEPLOY --repo Sagargupta16/confab --body true` |

OAuth apps (GitHub): "confab (prod)", callback <https://sagargupta.online/confab/auth/callback/github>; "confab (dev)", callback <http://localhost:5183/auth/callback/github>. The callback is `CONFAB_FRONTEND_URL` plus `/auth/callback/github`, so each environment's `CONFAB_FRONTEND_URL` must match its app.

With the switch on, a push to `main` runs the check jobs, then `migrate.yml` (`alembic upgrade head` in the `production` environment), then `deploy-frontend.yml`, which waits up to 10 minutes for `/api/health` to report the frontend's version and mode `hosted`, and `/api/health/db` to say connected, before it publishes Pages.

## Gotchas

- The PyPI name `confab` belongs to another project (1.4, checked 2026-12-29). Never write `uvx confab` or `pip install confab` in docs; nothing is published, and the name to publish under is Sagar's call.
- Build wheels with `pnpm run package`, never `uv build` alone: the wheel picks up `static/` only if the page was built first.
- When `AWS_BEARER_TOKEN_BEDROCK` is missing, `bedrock.py` reads it from the Windows user environment, because the Claude desktop app does not pass it to processes it starts. Keep that fallback.
- Model ids and the `temperature` flag come from `community/bedrock-multi-model-mcp/src/data/text-models.json`, where each id was probed live. Reasoning models reject `temperature`. When support is unknown store `false`: leaving the field out always works, sending it to a model that rejects it fails the call.
- Reasoning models spend output tokens on thinking, so a small `maxTokens` gives an empty reply that looks like a failure. Keep their cap at 16384.
- Models do not know who they are unless told. Keep the identity lines of the system prompt in `chat.py`, or a model answers as the user or as another model.
- Kimi K3.1 and GLM 5.3 returned `ThrottlingException` on every call (2026-11-19), so those seats ship with `joined: false` and no price row.
- Image models go through InvokeModel in `us-west-2` (the model's `region`); text stays on Converse in `AWS_REGION` (default `us-east-1`). SD 3.5 Large needs `"mode": "text-to-image"` in the body; Ultra and Core reject it.
- Legacy and end-of-life models stay out of `models.json` (his ask). Before adding one, check <https://docs.aws.amazon.com/bedrock/latest/userguide/model-lifecycle-legacy.md> for the id without its `us.` prefix; models launched on or after 2026-09-07 carry their dates on their model cards. A saved chat that names a removed model falls back to the seat's default.
- All three `@stability` image models are on that page as Legacy, end of life 2027-05-09 (checked 2026-12-29).
- Prices are the regional `us.` figure, not the cheaper global one. The long-prompt tiers of Haiku 5.5 and the GPT-6 models are not applied.
- Vercel entrypoint: `src.confab.main:app`. `confab.main:app` fails the build (`PYTHON_ENTRYPOINT_NOT_FOUND`).
- Inside `backend/src/confab/` use relative imports only: at runtime the module is `src.confab.main`, so `from confab.x` passes locally and breaks on Vercel.
- Server-sent events can stall for tens of seconds on Vercel and then catch up, so the page never treats a silent stream as an error.
- The worker thread outlives a dropped connection by design. On Vercel the function cap is 300 s, so a round starts no new reply after 240 s, and a round whose heartbeat is older than 330 s counts as dead. A probe on 2026-11-19 saw Vercel keep the thread running once after the client left; do not count on it.
- Migrations must be additive (never drop or rename in the same release): Vercel goes live before the migrate job runs, so new code briefly meets the old schema. Hosted schema changes run only in that job; the local SQLite file upgrades itself at startup.
- `max_hops` of `-1` means no cap. The paragraph `system_prompt` adds then, asking each model to stop once the group agrees, is what ends such a round.
- A model mentioned twice in a round answers once, except that a waiting image seat takes the newest reply that names it as its prompt. Both are on purpose.
- Code mode (0.6.0): which models can call tools was probed live on 2027-01-01 over streaming Converse. GPT-OSS puts its own marks in the tool name (cut in `bedrock.py`, or the next call is refused), Magistral Small writes the call as text, Pixtral Large has no tools in streaming mode. Nova thinks aloud in `<thinking>` tags once tools are on, and a line in the prompt against it changed nothing. Store `tools: false` when unknown.
- With tools on, `toolConfig` has to stay on every call of the turn, and signed reasoning goes back unchanged, or Converse refuses the turn.
- Keep `frontend/src/mentions.ts` identical to `MENTION` in `chat.py`.
- The preview pane cannot load a Vite server started with `--host 127.0.0.1`; leave the flag off.
- `frontend/pnpm-workspace.yaml` overrides `workbox-build>glob` to clear glob and minimatch advisories; remove it once workbox-build depends on glob 15 or later (7.4.1 still asks for 11, checked 2027-01-01). Never override minimatch itself: the build passes but the service worker's precache list silently shrinks. After any PWA build change, check that the `precache N entries` line of `pnpm run build` has not dropped (31 on 2026-11-20).
- There is no `.env.example`: the workspace permission rules deny writing `.env*` files. The variables are documented in the README.

## Rules here

- Local mode has no login, so it stays loopback only: keep `127.0.0.1` in `cli.py` and all three checks of `_LoopbackOnly` in `main.py` (local Host header, loopback client, no cross-site write). The Host check is what stops DNS rebinding. A TestClient needs `base_url="http://127.0.0.1:8011"` and `client=("127.0.0.1", 5000)` to pass it.
- Code mode is local only: `main.py` adds `folders.py`, `modes.py` adds the preset and `chats.py` accepts a folder only when `settings.is_local`. Only the Apply route writes a file, and only what the saved diff shows. Every path from a model goes through `_locate` in `workspace.py`: no drive, no `..`, no link or junction, no private name. After a change there, try `.env` in odd spellings, a junction, `a:b`, a UNC path and a stale file against it again.
- The sign-in cap in `oauth.py` is per client with an overall ceiling, and counts finished attempts too. On Vercel the client key comes from `x-real-ip`, which is trusted from Vercel's docs, not probed, so use it for this limit only, never as identity.
- A stopped reply has no `usage` and no `cost`: Converse reports tokens only at the end of a call. Never estimate one.
- Hosted mode fails closed: a missing or malformed variable stops the start. Add a new hosted dependency to `settings.problems()` in the same change.
- In checks, override `deps.current_user` and `github.get_github` with fake ids.
- Keep every chat query behind `owned_chat`.
- Never log or return the bearer token, and never add an endpoint that echoes environment variables.
- Never put exception text in an API response. A failed call maps to a fixed line in `REASONS` (`chat.py`) and the detail goes to the API log.
- A new model enters `models.json` only after a live call to it has worked. A price enters `prices.json` only from the AWS price list read that day; a model without one shows tokens only.
- Every text model call goes through the Converse API on the `us.` profile ids.
