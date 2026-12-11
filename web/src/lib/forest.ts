import { ticks, tickStep } from 'd3-array';

import type { Standing } from '@/lib/report';
import { systemName, type SystemNames } from '@/lib/systems';

export interface Estimate {
  score: number;
}

const TICKS = 5;

/**
 * Returns the values a forest plot draws gridlines at: both domain ends, and the round values
 * between them that sit at least half a step from either end, so no two labels crowd.
 */
export function forestTicks([start, stop]: [number, number]): number[] {
  const step = tickStep(start, stop, TICKS);
  const inner = ticks(start, stop, TICKS).filter(
    (tick) => tick - start >= step / 2 && stop - tick >= step / 2,
  );
  return [start, ...inner, stop];
}

/** Returns the ticks a narrow forest plot labels: both ends. */
export function sparseTicks(domain: [number, number]): number[] {
  const all = forestTicks(domain);
  return [all[0], all[all.length - 1]];
}

/**
 * The axis width the narrowest interval between ticks needs, in CSS pixels, for every tick to keep
 * its label apart from its neighbors'. The `axisFits` variants in `ScoreTrack.tsx` match it.
 */
const INTERVAL_WIDTH = 40;

/**
 * Returns how many of the narrowest tick intervals span the axis, rounded up, so that labelling
 * every tick needs `INTERVAL_WIDTH` pixels for each. The end intervals can be as short as half
 * the others.
 */
export function axisIntervals(domain: [number, number]): number {
  const all = forestTicks(domain);
  const gap = Math.min(...all.slice(1).map((tick, i) => tick - all[i]));
  return Math.ceil((domain[1] - domain[0]) / gap);
}

/** Returns the ticks a forest plot labels on an axis `width` CSS pixels wide. */
export function labelledTicks(domain: [number, number], width: number): number[] {
  return width >= axisIntervals(domain) * INTERVAL_WIDTH
    ? forestTicks(domain)
    : sparseTicks(domain);
}

/**
 * Why a row has no estimate: a system whose votes do not yet connect it to the reference, or a
 * system with no votes.
 */
type Unplaced = 'unranked' | 'no-votes';

/** What a forest prints in the row of a system it cannot place. */
export const unplacedText: Record<Unplaced, string> = {
  'unranked': 'unranked',
  'no-votes': 'no votes',
};

/** One system's row in a static forest plot, labelled by its display `name`. */
export type ForestRow = { system: string; name: string; href?: string } & (
  { estimate: Estimate; preliminary: boolean } | { unplaced: Unplaced }
);

const byName = (names: SystemNames) => (a: string, b: string) =>
  systemName(names, a).localeCompare(systemName(names, b));

/** Rows for a family before its first round closes, in display name order. */
export function unmeasuredRows(systems: string[], names: SystemNames): ForestRow[] {
  return systems.toSorted(byName(names)).map((system) => ({
    system,
    name: systemName(names, system),
    unplaced: 'no-votes',
  }));
}

/** Closed-round rows use only the report's standings and unranked systems. */
export function roundRows(
  href: (system: string) => string,
  { standings, unranked }: { standings: Standing[]; unranked: string[] },
  names: SystemNames,
): ForestRow[] {
  const unplaced = (system: string, reason: Unplaced) => ({
    system,
    name: systemName(names, system),
    unplaced: reason,
  });

  return [
    ...standings
      .toSorted((a, b) => b.score - a.score)
      .map((standing) => ({
        system: standing.system,
        name: systemName(names, standing.system),
        href: href(standing.system),
        estimate: standing,
        preliminary: true,
      })),
    ...unranked.toSorted(byName(names)).map((system) => unplaced(system, 'unranked')),
  ];
}

/** A mark a forest plot draws, which its legend names. */
export type LegendMark = 'score' | 'preliminary';

const LEGEND_ORDER: LegendMark[] = ['score', 'preliminary'];

/** Returns the marks a forest plot of `rows` draws, in legend order. */
export function legendMarks(rows: ForestRow[]): LegendMark[] {
  const drawn = new Set<LegendMark>();

  for (const row of rows) {
    if ('estimate' in row) {
      drawn.add(row.preliminary ? 'preliminary' : 'score');
    }
  }

  return LEGEND_ORDER.filter((mark) => drawn.has(mark));
}

/** Returns the marks of several plots that share one legend, in legend order. */
export function unionMarks(plots: LegendMark[][]): LegendMark[] {
  const drawn = new Set(plots.flat());
  return LEGEND_ORDER.filter((mark) => drawn.has(mark));
}
