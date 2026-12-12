# Arena

The arena scores families by blind pairwise votes and records each choice. See the [module map](architecture.md#module-map) for `bench` boundaries and [TypeScript](../conventions/typescript.md#the-voting-worker) for the voting Worker in `web/worker/`.

## Publication and Closing

`bench` publishes outputs and reads votes via Cloudflare's D1 REST API ([Running](../guide/running.md#voting)). Production votes on public and synthetic cases when `public_voting` is set, and private D1 holds all other cases.

`prepare` pins the sealed collection, reconstructs family, cases, and listed systems for the target, and stages normalized rows in private D1 (`public_voting` required for production). `inspect` shows instructions, checklists, passing outputs under system names, and failing or ungraded outputs with gates. Publishing that exact ID approves it.

- **Identities.** Publication IDs digest content and target without the ID, verified on prepared reads. Case keys digest instruction and checklist, and output keys digest family, job, and trial to keep votes across republishes. Duplicate cases fail before partitioning. Staging accepts production targets, and private publications enter private D1 only.
- **Task verdicts.** Tests set task verdicts even after agent errors. Passing outputs can join voted pairs, failed outputs lose settled comparisons, and ungraded outputs sit out. Pass rates follow [test pass rate](ranking.md#test-pass-rates).
- **Content.** Only passing outputs carry content. All outputs store verdict, length, and content digest for settled comparisons. HTML stores the unchanged eligible extracted document with its digest and a `null` text length.
- **Publishing.** Production refuses private cases. Preparation inserts cases and outputs idempotently, verifies content identity, and records immutable collection and case provenance. Publishing stages rows and eligible pair cases before activation, so reruns finish partial runs and active IDs change nothing.

Preparing an existing publication ID compares every published output's complete canonical record across collections, ignoring outside outputs. Identical records reuse and print original preparation and provenance. Different measurements or gates require an explicit regrade or rerun.

Publish official rounds sequentially because stores have independent read views. Publications store each published system's canonical `GenerationSpec` and `pool_digest` ([Systems](systems.md#fingerprints)). Official publishing refuses conflicting specs for system IDs with valid ballots in either store, including undo-window and restorable excluded ballots. Assign a distinct ID before preparing again.

`bench close` cuts both D1 stores at one timestamp, reading inventory, ballots, and exclusions per store in one SQL statement. Disabling `public_voting` preserves past production votes and ignores active production inventory. Stores lacking active inventory and eligible ballot history contribute no cut.

Closing verifies cut counts and canonical digests before sealing content-addressed facts in private D1. Snapshots freeze category order, closing code revision, and active collection pins. `--snapshot <id>` recloses from those frozen facts.

- **Ballots.** Votes count past the [undo window](#vote-api) when both original outputs passed on that case with distinct content, resolving case, category, split, and metadata via publication ID. Editing instructions or checklists creates a new case key, keeping old ballots on the original question. Excluded and ineligible votes enter `dropped_votes`.
- **Pooling.** Active cuts must share reference, defects, and shared system labels with disjoint case and output keys, and canonical fingerprints must match across all evidence. Published systems use current labels. Retired systems retain their ballot labels. Browser IDs and moderation stay store-scoped. Eligible cross-store duplicates count once, and conflicts stop closing.
- **Settlements and measurements.** Active inventory supplies settled comparisons and pins the collection for latency, tokens, and cost. Historical ballots supply votes, tags, and lengths.
- **Report.** Only `bench close` builds public reports from sealed snapshots, counting deduplicated eligible ballots across stores. Store cutoffs (largest vote ID older than the undo window, or zero) stay private. Output contents and network tags stay outside snapshots and reports.

## Blinding

A blinded pair contains the approved instruction, checklist, category, output text or diff, and a random pair ID. HTML pairs omit output strings and derive two authenticated preview URLs from pair ID and side.

System names, fingerprints, output keys, timings, and per-system counts stay in the Worker, and errors carry fixed messages. Output content can still identify authors, so publication review must verify exact shown content.

## Pairs and Skips

Balanced coverage chooses comparisons and a keyed per-voter order breaks all ties, so skipping, reloading, undoing a vote, or retrying preserves the draw.

- **Candidates.** Active cases and unordered system pairs where both systems passed with a distinct-content sample pair and no vote from that browser.
- **Keyed rank.** HMAC-SHA-256 under `ACTOR_KEY` over browser, family, and item fixes an unpredictable per-voter order.
- **Draw.** Picks the candidate system pair with fewest counted family votes (ties to lowest rank), then lowest-rank case and distinct-content sample pair, ordering panes by its lowest rank bit.
- **Pending pair.** One per browser per family, returned by `GET /api/pair` across reloads and tabs during the active publication. Cleared on vote, skip, new publication, or daily cron 30 days after issue.
- **Skip.** Keeps the system pair and cycles to the voter's next case under a fresh pair ID, making late votes on the skipped ID stale. Single-case pairs stay put. Skips store nothing else, and coverage counts only votes.

Fixing the system pair before display and releasing it only on a vote prevents skipping toward recognized systems. Undoing a vote and casting it again preserves counts and repeats the next draw.

Gate failures and identical outputs settle comparisons without a display side. A failure loses to a pass, two failures count as both bad, and identical passing outputs tie. Sample pairings carry weight `1 / (product of sample counts)`, capping each case at one settled vote per system pair.

Publications freeze these output facts until superseded. Undone and excluded votes stay out of the fit.

## Vote Store

`web/wrangler.toml` names the account and D1 databases, `web/migrations/` defines tables, and `web/worker/` serves each target's vote API.

| Store         | Holds                                                         |
| ------------- | ------------------------------------------------------------- |
| Production D1 | Public votes for `public_voting` families                     |
| Staging D1    | Separate database validating publications and runtime changes |
| Private D1    | Non-public cases, prepared publications, and sealed snapshots |

## Private Voting

The private Worker serves the same vote API behind its configured access policy ([private publication procedure](../guide/running.md#private-voting)). Its D1 database and signing keys persist independently of the checkout. Stored cases retain their source and coarse split (`public`, `held-out`, or `private`).

## Moderation

Each vote stores its actor ID, an opaque keyed network tag ([Admission and Limits](#admission-and-limits)), and `elapsed_ms` from pair issue to recording. `bench arena votes` lists tags as copyable handles.

`exclude` and `restore` atomically update recorded votes matching a family plus one tag, one actor, or vote IDs. `exclude` skips already-excluded rows, keeps their first reason, and reports the changed count. Later votes from that tag or actor still count until excluded.

Excluded votes stay stored and prevent that browser from voting on the comparison again. Cuts, `status`, and rounds separate excluded from counted votes. Browser totals include both. Exclusions inside the [undo window](#vote-api) can shift the undoable vote. Closed reports update on the next `bench close`.

Speed, minority preferences, and owner disagreement are investigation signals only. No vote is excluded automatically or for its outcome alone.

## Schema Changes

`web/migrations/` holds numbered Wrangler D1 migrations applied via `wrangler d1 migrations apply` and tracked in `d1_migrations`. Deploy updates production, operators update staging ([Running](../guide/running.md#setting-up-a-vote-store)), and Python and Worker tests apply the same files. Merged migrations never change.

Migrations hold schema SQL only (sole exception to the rule against migrations) and must stay compatible with the running Worker because deploy applies SQL before code and `wrangler rollback` keeps the schema. Each schema change adds the next numbered migration and updates `src/assistant_bench/schema.py` and `web/worker/schema.ts`, verified by `tests/test_schema.py` and `web/worker/schema.test.ts`.

## Vote API

- **Pair state.** `votes` counts the browser's family votes, `remaining` counts its candidates, and `undo` holds the latest undoable vote's opaque pair ID or `null`.
- **HTML previews.** HTML pair state omits `a` and `b`. Previews require actor ownership of that pending pair in the active HTML publication and invalidate on vote, skip, publication change, or undo (which issues new URLs).
- **Preview isolation.** Responses enforce private `no-store`, no referrer, disabled DNS prefetch, and a sandbox CSP permitting only inline CSS and data images or fonts. Empty-sandbox iframes block JS, forms, external loads, and parent-origin access, keeping native disclosures and document fragments available. Unavailable previews prompt an outer-page reload because Chromium can drop Strict cookies on iframe reloads.
- **Recording.** Copies pending-pair systems from outputs, records `elapsed_ms` from issue, accepts only publication-listed issues, and clears matching pending receipts in one transaction. A retry with the same choice and issues returns 204. A receipt without a pending pair or matching vote returns `stale_pair`.
- **Batch voting.** An admitted browser requests 1 to 8 blinded pairs with `POST /api/pair/batch`. It receives any current pair and finishes its open batch before drawing more. Changing publication clears pending receipts for that family. `POST /api/votes/batch` commits up to 8 votes in one transaction with one timestamp, returning ordered `recorded`, `identical`, `stale_pair`, or `invalid_request` results. Review each pair before submitting.
- **Confirmation.** `POST /api/votes/confirm` checks the browser's vote by pair ID, returning 204 when choice and issue sets match and 409 `stale_pair` otherwise. Browsers check once after network or gateway failure and refresh on mismatch before manual retry.
- **Undo.** Withdraws the named vote if it is the browser's latest counted vote in the family and less than 10 minutes old. One transaction restores the comparison with original issue time and fresh pair ID, replacing ordinary pending pairs and keeping batch receipts open. Repeat or stale targets return `nothing_to_undo` to trigger a refresh.
- **Errors.** Responses set `Cache-Control: no-store`, and rate overflows return 429 `rate_limited`. One error hook maps refusals to fixed codes and other failures to 500 `unavailable`. Invocation logs stay off, so Workers Logs record only hook routes and errors, never addresses, tags, cookies, or bodies.

Public deployments return `TURNSTILE_SITEKEY` in the admission challenge so one site build serves every environment. Private Workers verify an Access JWT's signature, issuer, audience, expiry, subject, and allowed owner email before any response.

Private `/vote/` HTML creates the configured owner actor if absent and sets the signed cookie. Private API calls lacking it return 401 `reload_required` to reload without Turnstile. Owner actors have no age limit, and their configured opaque ID preserves progress across allowed login addresses and devices.

## Admission and Limits

`web/worker/limits.ts` defines the limits below, and `ratelimits` in `web/wrangler.toml` sets the per-minute request limit.

| Lever             | Control and limit                                                                                                                                    |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| New browsers      | Turnstile solve on `POST /api/actors` (siteverify for `TURNSTILE_HOSTNAME`), max 5 per network tag in 24 hours                                       |
| Request floods    | Rate Limiting binding of 60 requests per 60 s by browser (or network tag before admission)                                                           |
| Forged identities | `__Host-bench-actor` cookie (HttpOnly, Secure, SameSite=Strict, `ACTOR_KEY`-signed, 400 days). POST requires `Origin` = `APP_ORIGIN`, 16 KB max body |

Admission inserts count new browsers per network tag, returning `daily_limit` when full. Admitted browsers can vote on all eligible comparisons.

Network tags are HMAC-SHA-256 under `IP_TAG_KEY` over IPv4 addresses or IPv6 /64 prefixes. Raw addresses are never stored in rows or Workers Logs, and the daily cron clears tags older than 60 days from votes and browsers.
