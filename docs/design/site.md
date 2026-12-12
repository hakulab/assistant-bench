# Site

The `web/` Astro project shares components across the static public results site and the runtime vote page. See [TypeScript](../conventions/typescript.md) and [CI](../conventions/ci.md#deploy).

## Results

Public eligibility is separate from voting. Only `public = true` families publish to the site, while hidden families can still collect votes. Before a first close, public families list unmeasured systems under current display names, and closed rounds freeze public identities.

Titles and meta tags use full family names. Builds reject incomplete report metadata, public IDs missing an aspect prefix, and report-family scorer mismatches.

Board paths serve the latest closed round, and every round keeps a dated URL preserving filters. System pages lead with the latest appearance, retain each row's frozen label, fingerprint, reference, and method, and link sibling boards. Compare scores within a family round because references can change.

Shared registries supply scorer steps, labels, and methodology links. Captions explain configuration, legends show plotted marks only, and definitions open by tap, click, or Enter.

| Board    | Scale and filters                                                                            | Additions                                                                                       |
| -------- | -------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| Votes    | One round, shared scale, category filters refit to the reference and mark family-wide values | Cost and latency Pareto frontier, omitting missing points                                       |
| Tests    | 0 to 100% pass rates, 95% intervals, category filter in the URL, task counts                 | [Reported measurements](reports.md#results), leader and systems its paired test cannot separate |
| Checkers | Same pass-rate scale, category filter and case counts                                        | Prompt effects, per-rule pass rates, paired leader comparison                                   |

Charts match table twins and tooltips. Static point plots are tables. Token and latency ranges show observed percentiles.

## The Vote Page

Default builds emit `/vote/`, while GitLab Pages omits it when `CI_PAGES_URL` is set. Vote data stays out of builds and loads at runtime from the same-origin [vote API](arena.md#vote-api).

| Mode            | Behavior                                                                                                                                                |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Public runtime  | Before admission, browsers pass an inline interaction-only Turnstile check, allowed by `/vote/*` in `web/public/_headers` as the only third-party embed |
| Private runtime | Cloudflare Access gates all routes, admitting the owner on `/vote/` as one actor across allowed logins                                                  |
| Static preview  | Renders unavailable without the API                                                                                                                     |

Tab drafts hold only while the server serves the same pair. Reloads never submit votes, and closing a tab clears drafts.

Prompts and checklists stay separate because models never see checklists. Outputs render as text, diffs, or isolated HTML in responsive iframes whose scroll position the parent cannot restore. See [Voting](../guide/voting.md) for controls and shortcuts.

Nothing starts preselected, and new pairs clear focus for keyboard shortcuts. The UI hides identities, timing, and errors beyond the API message.

## Design Direction

Wordmark and favicon use capped-line artwork. Elsewhere, use ink text, one ultramarine accent, tabular numerals, and no card grids or hero numbers.

Use IBM Plex Sans for text, Sarasa Gothic SC or Source Han Sans SC for Chinese when installed, and Maple Mono for code. Charts use one series hue and one emphasis hue for the hovered or current system.

Avoid fixed slots in aspect and family lists. Keep visible copy minimal, moving detail into tap-accessible tooltips or popovers.

Avoid lone trailing words in headings, paragraphs, labels, and notes. Audit light and dark screenshots at phone and desktop widths for orphan words, touching elements, uneven gaps, and mismatched padding.
