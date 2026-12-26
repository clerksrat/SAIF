# January 2027 shot-quality ATS page

The standalone static route is `/cbb-picks/` in Netlify's `docs` publish directory. It links back to `/cbb`, and makes no changes to the old board, model, service worker, Pi, or private ledger. Nothing in `tests/` is deployed by that configuration. The preview fixture is invented.

## Feed v1

The current draft reads `shot-quality-v1.json` on `saif-picks-feed`, a dedicated non-production branch of the SAIF repo. The browser requests it without credentials. Before using that transport, verify actual production branch and branch deploy settings in Netlify, and verify the runner can safely write and read back the intended file without any production deployment. Do not publish the private spreadsheet, a range view, or the runner's raw snapshots. Use the synthetic fixture only in local or isolated rehearsal environments before launch.

The runner should construct a fresh object from an explicit field allowlist, validate it before any write, and reject unpublished slates rather than backfill them. The JSON schema is represented by `synthetic-slate.json` and enforced by `validate()` in the browser; the browser check is not a substitute for verifying output before publication. The public branch preserves all prior versions, so a record being subsequently removed does not remove it from public history. Never pass source IDs, keys, private URLs, archive payloads, headers, unrelated notes, mirror tickets, or totals to the publisher.

- `schemaVersion`: `1`. `modelVersion`: `shot-quality-ats-v1`.
- `slateDate`: ET date (`YYYY-MM-DD`). `publishedAt`: actual publication timestamp, in ISO 8601 with an offset or `Z`. `archiveAt`: verified pre-7 AM ET quote snapshot timestamp, required for `PICKS` and `PASS`, null for other states. Pre-tip publication must be verified, not inferred from earlier private entry logging.
- `status`: `PICKS` (one or more validated originals), `PASS` (valid archive and no qualifiers), `NO_SLATE` (schedule positively confirms no games), `RUN_FAILURE` (input/run/write verification failure; if even the marker cannot be written, old slates expire automatically), proposed `EVALUATION_CLOSED` (Feb 1 grade-only closeout).
- `picks`: array, empty outside `PICKS`. `away` and `home` are game team names; `side` equals the selected team label; `line` is the signed spread from that team's perspective; `book` is `DraftKings`, `FanDuel`, or `BetRivers`; `price` is signed American odds; `tipAt` is the scheduled tip timestamp including offset or `Z`.
- `record`: January originals only, W/L/P and net units at entry price, no mirrors. `throughDate` is the latest verified graded January slate date, null if none. `clv.covered` is the count of settled originals with two independent exact-spread non-offer reference books in the same eligible 5–60 minute pre-tip snapshot. `clv.meanPp` is the mean stored `price_CLV_pp` across those picks, null when coverage is zero. Positive values mean the entry was better than the two-reference no-vig close. Use February only to finish grading January, not to extend the trial.

Public transport can cache the branch pointer. Do not assume the private entry cutoff guarantees public availability: measure raw response cache/freshness and verify the dated read-back on the actual page. A stale payload can supply only its clearly dated running record, never current picks.

## Checks

1. `node --test tests/cbb-picks/validate.test.mjs`
2. `python tests/cbb-picks/preview.py` with Playwright and Chrome/Chromium installed. It serves `docs` locally, advances the clock, and intercepts the public JSON request with a synthetic fixture. The preview does not need live data or credentials.
3. Dec 30–31 isolated rehearsal: verify freeze < matching archive < cutoff, reconcile public-safe export against sealed entries, exercise live pick and failed/missing feed states, and verify browser output. Test yesterday's record and no stale picks after rollover. Do not use a public Dec feed to test real picks.
4. Before Jan 1 production launch: confirm the preview did not touch the old board; confirm the target repository, branch, and deployment trigger and that daily feed updates incur no unwanted deploys; verify runner permission, exact outbound schema, read-back, and no secrets or December slates. No bets are placed by this system.
