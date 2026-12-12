# TypeScript

## Layout

Site sources live in [web/src/](../../web/src/) and the voting Worker in [web/worker/](../../web/worker/).

- [web/src/vote/vote.astro](../../web/src/vote/vote.astro) holds the vote page, injected by [voting.ts](../../web/src/integrations/voting.ts) so `pages/` contains public routes only.
- [web/src/components/scorers/](../../web/src/components/scorers/) holds the scorer registry plus each scorer's board, home panel, and methodology section.
- [web/src/env.d.ts](../../web/src/env.d.ts) declares `.astro` module shapes for plain TypeScript and ESLint.
- [web/src/test/](../../web/src/test/) holds shared helpers plus page, built-site, and Wrangler config tests.

## Comments

Use `/** */` TSDoc on declarations and members so editors show hover docs, and `//` inside function bodies.

## Reports

Build only from committed public families, labels, and reports. Exclude the private data directory. Keep the strict Pydantic and Zod report schemas aligned on nullability and public identity.

Browser validation uses `zod/mini` because classic Zod probes `eval` and violates the page CSP. Keep classic Zod in content loaders and schema modules, importing only types elsewhere.

Dispatch scorer and render behavior, including methodology links, through shared registries. Never branch presentation on family names.

## Components

- Add shadcn/ui components via `pnpm exec shadcn add <component>` from `web/`, preserving keyboard behavior, space limits, and contrast when adapting them.
- Prefer component variants and Tailwind utilities, reserving raw CSS for theme tokens. Give each shared appearance one component, variant, or class constant.
- Keep prose within `measure` and page blocks `stack` apart. Use flex `gap` because Astro's `display: contents` island wrappers break sibling margins.
- Hydrate only interactive islands with serializable props. Store filters in `useSearchParam`, and use separate static routes when choices need different datasets.

## Charts

Use `PlotFigure` and shared chart primitives for responsive sizing, measured label margins, marks, and axes. Derive point-plot domains consistently and show clipped outliers. Closed rounds render their frozen method, rules, and public identities.

Pass `logTicks` to log-axis `text` because Plot's default formatter blanks spans under a decade. Take colors from CSS variables, and recheck lightness, chroma, color-vision separation, and contrast in both themes before changing series or emphasis hues.

Give each chart a table with the same values and limit tooltips to those values. Static point plots can serve as their own table. [Site](../design/site.md) owns presentation and interaction rules.

## The Voting Worker

Share API schemas in `lib/arena.ts` and import `zod/mini` as a namespace because its named `z` export pulls in the full Zod bundle. Leave bindings generated from `web/wrangler.toml` untracked.

Query D1 through Kysely in [db.ts](../../web/worker/db.ts) against [schema.ts](../../web/worker/schema.ts), which [schema.test.ts](../../web/worker/schema.test.ts) checks against the migrations. Keep atomic writes in one SQL statement or D1 batch. See [Arena](../design/arena.md) for admission and retention and [Site](../design/site.md#the-vote-page) for voting interactions.
