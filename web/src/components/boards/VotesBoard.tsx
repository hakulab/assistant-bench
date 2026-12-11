import { useMemo } from 'react';

import { Filter } from '@/components/boards/Filter';
import {
  Leaderboard,
  leaderboardMarks,
  type LeaderboardRow,
} from '@/components/boards/Leaderboard';
import { CategoryForests, categoryMarks } from '@/components/charts/CategoryForests';
import {
  paretoFrontier,
  ParetoScatter,
  type ScatterPoint,
} from '@/components/charts/ParetoScatter';
import { TableTwin } from '@/components/charts/TableTwin';
import { Disclosure } from '@/components/site/Disclosure';
import { ForestLegend } from '@/components/site/Forest';
import { note, Section, stack, Stat, statList } from '@/components/site/PageParts';
import { Hint } from '@/components/site/Term';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type { Category } from '@/lib/categories';
import { unplacedText } from '@/lib/forest';
import {
  formatCost,
  formatCount,
  formatCountOf,
  formatScore,
  formatSeconds,
  MISSING,
} from '@/lib/format';
import { categoryTerms, terms } from '@/lib/glossary';
import { roundMethod, type BoardLabels } from '@/lib/method';
import { systemPagePath } from '@/lib/paths';
import { displayVoteScores, NET_DOMAIN } from '@/lib/ranking';
import type {
  CategoryBoard,
  CategoryStanding,
  CostGap,
  Standing,
  VotesResults,
} from '@/lib/report';
import type { VotesReport } from '@/lib/reports';
import { reportNames, systemName, type SystemNames } from '@/lib/systems';
import { useCategory } from '@/lib/use-category';

const closedTime = new Intl.DateTimeFormat('en', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'UTC',
});

interface VotesBoardProps {
  /** The board's path, which each system's page extends. */
  base: string;
  /** The closed round the board shows. */
  round: VotesReport;
  /** What the board calls its outputs and their figures, from `boardLabels`. */
  labels: BoardLabels;
}

function leaderboardRows(
  base: string,
  results: VotesResults,
  category: Category | null,
  names: SystemNames,
): LeaderboardRow[] {
  const row = (fit: CategoryStanding, standing: Standing | undefined): LeaderboardRow => ({
    system: fit.system,
    name: systemName(names, fit.system),
    href: standing ? systemPagePath(base, fit.system) : undefined,
    standing,
    score: fit.score,
    votes: fit.votes,
    preliminary: true,
  });

  if (category === null) {
    return results.standings.map((standing) => row(standing, standing));
  }

  const standings = new Map(results.standings.map((standing) => [standing.system, standing]));
  const board = results.categories.find((item) => item.category === category);

  return (board?.standings ?? []).map((refit) => row(refit, standings.get(refit.system)));
}

/** The family board's systems by score, then the systems only some category board ranks. */
function categorySystems(results: VotesResults): string[] {
  const ranked = results.standings.toSorted((a, b) => b.score - a.score);
  const refits = results.categories.flatMap((board) => board.standings);

  return [...new Set([...ranked, ...refits].map((item) => item.system))];
}

function scatterPoints(rows: LeaderboardRow[], x: (standing: Standing) => number | null) {
  return rows.flatMap((row): ScatterPoint[] => {
    const value = row.standing ? x(row.standing) : null;

    return value === null
      ? []
      : [{ system: row.system, name: row.name, x: value, score: row.score }];
  });
}

function RoundSummary({ round }: { round: VotesReport }) {
  const { results } = round;

  return (
    <div className="flex flex-col gap-3">
      <dl className={statList}>
        <Stat
          label={terms.votes.term}
          detail={
            <>
              from {formatCountOf(results.voters, 'voter')} ·{' '}
              <span className="whitespace-nowrap">{formatCountOf(results.cases, 'case')}</span>
              {results.dropped_votes > 0 && (
                <>
                  , <Hint term={terms.leftOut}>{formatCount(results.dropped_votes)} left out</Hint>
                </>
              )}
            </>
          }
        >
          {formatCount(results.votes)}
        </Stat>
      </dl>
      <p className={note}>
        As of{' '}
        <time dateTime={round.closed_at}>{closedTime.format(new Date(round.closed_at))} UTC</time>.
      </p>
      <Disclosure summary="Round settings">
        <p className={note}>{roundMethod(results.method)}</p>
      </Disclosure>
    </div>
  );
}

/** One system's score in a category, with its vote count, or why the category has no score. */
function CategoryCell({ board, system }: { board: CategoryBoard; system: string }) {
  const refit = board.standings.find((item) => item.system === system);

  return (
    <TableCell numeric>
      {refit ? (
        <span className="flex flex-col items-end leading-tight">
          {formatScore(refit.score)}
          <span className="text-xs text-muted-foreground">
            {formatCountOf(refit.votes, 'vote')}
          </span>
        </span>
      ) : (
        <span className="text-xs text-faint">
          {unplacedText[board.unranked.includes(system) ? 'unranked' : 'no-votes']}
        </span>
      )}
    </TableCell>
  );
}

const costGapText: Record<CostGap, string> = {
  unpriced: 'unpriced',
  unreported: 'usage unreported',
};

/** A family's leaderboard, category forest plots, and cost and latency scatters for one round. */
export function VotesBoard({ base, round, labels }: VotesBoardProps) {
  const { systems } = round;
  const results = useMemo(() => displayVoteScores(round.results), [round.results]);
  const names = useMemo(() => reportNames(systems), [systems]);
  const boards = results.categories;
  const [category, filter] = useCategory(boards.map((board) => board.category));
  const unranked =
    category === null
      ? results.unranked
      : (boards.find((board) => board.category === category)?.unranked ?? []);

  const rows = useMemo(
    () => leaderboardRows(base, results, category, names),
    [base, results, category, names],
  );
  const order = useMemo(() => categorySystems(results), [results]);

  const measured = useMemo(
    () =>
      rows
        .toSorted((a, b) => b.score - a.score)
        .flatMap((row) => (row.standing ? [{ ...row, standing: row.standing }] : [])),
    [rows],
  );

  const costPoints = useMemo(
    () => scatterPoints(rows, (standing) => standing.mean_cost_usd),
    [rows],
  );

  const latencyPoints = useMemo(
    () => scatterPoints(rows, (standing) => standing.latency_sec?.p50 ?? null),
    [rows],
  );

  const costGaps = measured.flatMap(({ name, standing }) =>
    standing.cost_gap === null ? [] : [`${name} (${costGapText[standing.cost_gap]})`],
  );

  const costFrontier = new Set(paretoFrontier(costPoints).map((point) => point.system));
  const latencyFrontier = new Set(paretoFrontier(latencyPoints).map((point) => point.system));

  return (
    <div className={stack}>
      {filter && <Filter {...filter} />}

      <RoundSummary round={round} />

      <div className="flex flex-col gap-4">
        <p className={note}>
          Expected net points per 100 comparisons against {systemName(names, results.reference)}.
        </p>
        <Leaderboard
          rows={rows}
          ranked={category === null}
          referenceSystem={results.reference}
          domain={NET_DOMAIN}
          referenceTerm={terms.reference}
          preliminaryTerm={terms.preliminary}
          gateFailures={labels.gateFailures}
        />
        {unranked.length > 0 && (
          <p className={note}>
            <Hint term={terms.unranked} />
            {': '}
            {unranked
              .map((system) => systemName(names, system))
              .toSorted((a, b) => a.localeCompare(b))
              .join(', ')}
          </p>
        )}
        <ForestLegend className="max-lg:hidden" marks={leaderboardMarks(rows)} />
      </div>

      {boards.length > 0 && (
        <Section title="Categories">
          <ForestLegend marks={categoryMarks(boards)} />
          <CategoryForests categories={boards} systems={order} names={names} domain={NET_DOMAIN} />
          <TableTwin>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>System</TableHead>
                  {boards.map((board) => (
                    <TableHead key={board.category} numeric>
                      {categoryTerms[board.category].term}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {order.map((system) => (
                  <TableRow key={system}>
                    <TableCell>{systemName(names, system)}</TableCell>
                    {boards.map((board) => (
                      <CategoryCell key={board.category} board={board} system={system} />
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableTwin>
        </Section>
      )}

      {(costPoints.length > 0 || latencyPoints.length > 0) && (
        <Section title="Score against cost and latency">
          <p className="flex gap-2 text-sm text-muted-foreground">
            <span className="flex h-lh w-5 shrink-0 items-center" aria-hidden="true">
              <span className="h-0.5 w-full bg-faint" />
            </span>
            Pareto frontier: no other system scores higher for less
          </p>
          <div className="grid gap-6 lg:grid-cols-2">
            {costPoints.length > 0 && (
              <figure className="flex flex-col gap-1">
                <figcaption className="text-sm text-muted-foreground">
                  Mean cost per {labels.unit}
                  {costGaps.length > 0 && `, leaving out ${costGaps.join(', ')}`}
                  {category !== null && ', over all categories'}
                </figcaption>
                <ParetoScatter
                  points={costPoints}
                  label={`Cost per ${labels.unit}`}
                  format={formatCost}
                />
              </figure>
            )}
            {latencyPoints.length > 0 && (
              <figure className="flex flex-col gap-1">
                <figcaption className="text-sm text-muted-foreground">
                  Median latency{category !== null && ', over all categories'}
                </figcaption>
                <ParetoScatter points={latencyPoints} label="p50 latency" format={formatSeconds} />
              </figure>
            )}
          </div>
          <TableTwin>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>System</TableHead>
                  <TableHead numeric>Score</TableHead>
                  <TableHead numeric>Cost / {labels.unit}</TableHead>
                  <TableHead numeric>p50 latency</TableHead>
                  <TableHead>On the frontier for</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {measured.map((row) => {
                  const { system } = row;
                  const frontiers = [
                    costFrontier.has(system) && 'cost',
                    latencyFrontier.has(system) && 'latency',
                  ].filter(Boolean);
                  return (
                    <TableRow key={system}>
                      <TableCell>{row.name}</TableCell>
                      <TableCell numeric>{formatScore(row.score)}</TableCell>
                      <TableCell numeric>{formatCost(row.standing.mean_cost_usd)}</TableCell>
                      <TableCell numeric>
                        {formatSeconds(row.standing.latency_sec?.p50 ?? null)}
                      </TableCell>
                      <TableCell>{frontiers.join(' and ') || MISSING}</TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </TableTwin>
        </Section>
      )}
    </div>
  );
}
