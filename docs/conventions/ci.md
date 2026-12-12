# CI

## Checks

GitHub Actions runs on `main` pushes, PRs, and manual dispatch.

| Job                           | Responsibility                                                                 |
| ----------------------------- | ------------------------------------------------------------------------------ |
| nix / Nix (Linux)             | Flake checks (including Pages pins) and pre-commit hooks                       |
| nix / Nix (macOS)             | Darwin flake checks and dev shell build on pushes to `main` and manual runs    |
| python / Python Check (Linux) | Python tests and coverage                                                      |
| node / Node Check (Linux)     | Web and Worker tests and coverage                                              |
| Bench Check                   | Editor types, closed-report fingerprints, Docker trials, affected coding tasks |
| Web Check                     | Site lint, types, build, Worker dry-run bundle, `site-dist`                    |
| preview / Deploy Preview      | Static PR preview after Node and Web pass                                      |
| CI Result                     | Fails on any failed or cancelled check or preview                              |

Bench Check compares runnable system fingerprints with [closed reports](../design/systems.md#fingerprints). Core Docker trials run on every event, fetching pinned agents with the read-only GitHub token.

The coding-task selector compares the current tree with the PR base or previous `main` head. It checks changed, added, and renamed tasks. Manual runs and shared-code, config, dependency, or workflow edits run every coding task.

`main` requires CI Result, `codecov/patch` (`src/`), and `codecov/patch/web` (`web/`). Each patch status requires 80% changed-line coverage in its scope. [Codecov](../../codecov.yml) waits for both uploads.

Python and Node use `id-token: write` for OIDC uploads. Fork PRs upload without a token. Shared workflows accept `CACHIX_AUTH_TOKEN` for caching.

List every check and Deploy Preview in CI Result's `needs`. The result action queries the Actions API to catch matrix jobs cancelled before they start. Fork and Dependabot PRs skip previews because they lack deploy secrets.

Set each project job timeout to several times its measured passing duration, including full coding-family runs.

The web `pretest` script installs Playwright's Chromium headless shell on a cache miss. It relies on host system libraries because apt downloads on runners have exceeded the job timeout.

## Deploy

`web/wrangler.toml` defines Worker and database bindings. Secrets set via [Running](../guide/running.md#setting-up-a-vote-store) persist across deploys.

### Production

After CI Result passes on `main` HEAD, Deploy Voting authenticates with the `production` environment credential, applies voting D1 migrations, and deploys the Worker with `site-dist`. See [Closing a round](../guide/running.md#closing-a-round) to publish a report.

### GitHub previews

Static `pr-<number>` previews omit voting bindings and send `X-Robots-Tag: noindex`. The repository Cloudflare token publishes previews. The GitHub token maintains the PR comment with the stable preview and per-commit deployment URLs.

Deploy Preview (same-repo PRs, consuming `site-dist`) and Preview Cleanup (on PR close) share the `preview-<number>` queue. After joining the queue, Deploy Preview verifies the PR remains open at the event head SHA.

### GitLab Pages

`.gitlab/ci/pages.yml` builds outside the dev shell with `BENCH_NODE_IMAGE` and `BENCH_PNPM_VERSION`, checked against the dev shell by `pages-node` and `pages-pnpm` ([Development](development.md#toolchain-and-pins)). MR previews (`mr-<iid>/`, one-week expiry) require GitLab 17.11+ and Premium parallel deployments.

Pages publishes the default branch and omits the vote page, which needs the Worker. Astro reads the site URL and base path from `CI_PAGES_URL` and repo links from `CI_PROJECT_URL`. Checks run in GitHub Actions.

## Workflow Steps

Use literal blocks with `shell: bash` for multiline scripts so `actionlint` runs `shellcheck`. Keep multiline text in one heredoc and pre-assign command outputs to variables, since failed command substitutions inside heredocs do not trip `bash -e`.
