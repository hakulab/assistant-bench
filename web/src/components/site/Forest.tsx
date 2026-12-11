import { cn } from 'cn';
import type { ReactNode } from 'react';

import { ScoreDot, ScoreTrack, TrackAxis } from '@/components/site/ScoreTrack';
import { Hint } from '@/components/site/Term';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { unplacedText, type ForestRow, type LegendMark } from '@/lib/forest';
import { formatScore } from '@/lib/format';
import type { Term } from '@/lib/glossary';

interface ForestProps {
  rows: ForestRow[];
  domain: [number, number];
  caption: string;
  large?: boolean;
}

function scoreText(row: ForestRow): string {
  if (!('estimate' in row)) {
    return unplacedText[row.unplaced];
  }

  return `${formatScore(row.estimate.score)}${row.preliminary ? ', preliminary' : ''}`;
}

function details(row: ForestRow): Term {
  return {
    term: row.name,
    definition:
      'estimate' in row
        ? `Point score ${scoreText(row)}.`
        : row.unplaced === 'unranked'
          ? 'The available comparisons cannot support a standing in this round.'
          : 'No round has measured this system yet.',
  };
}

const legendKey: Record<LegendMark, { label: string; mark: ReactNode }> = {
  score: { label: 'Point score', mark: <ScoreDot preliminary={false} left="50%" /> },
  preliminary: { label: 'Preliminary', mark: <ScoreDot preliminary left="50%" /> },
};

export function ForestLegend({ marks, className }: { marks: LegendMark[]; className?: string }) {
  if (marks.length === 0) {
    return null;
  }

  return (
    <ul
      aria-label="Legend"
      className={cn('flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted-foreground', className)}
    >
      {marks.map((key) => (
        <li key={key} className="flex items-center gap-2">
          <span aria-hidden="true" className="relative h-4 w-9 shrink-0">
            {legendKey[key].mark}
          </span>
          {legendKey[key].label}
        </li>
      ))}
    </ul>
  );
}

export function Forest({ rows, domain, caption, large = false }: ForestProps) {
  return (
    <Table className="table-fixed">
      <caption className="sr-only">{caption}</caption>
      <colgroup>
        <col className="w-2/5 sm:w-48" />
        <col />
        <col className="w-17 sm:w-24" />
      </colgroup>
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead className="sr-only">System</TableHead>
          <TableHead className="h-6 p-0">
            <span className="sr-only">Point score axis</span>
            <TrackAxis domain={domain} />
          </TableHead>
          <TableHead className="sr-only">Score</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.system}>
            <TableHead scope="row" className="h-auto font-normal text-balance whitespace-normal">
              {row.href ? <a href={row.href}>{row.name}</a> : row.name}
            </TableHead>
            <TableCell className={cn('relative p-0', large ? 'h-11' : 'h-9')}>
              <span className="sr-only">{scoreText(row)}</span>
              <ScoreTrack
                domain={domain}
                estimate={
                  'estimate' in row ? { ...row.estimate, preliminary: row.preliminary } : undefined
                }
              />
            </TableCell>
            <TableCell numeric>
              <Hint term={details(row)}>
                {'estimate' in row ? (
                  formatScore(row.estimate.score)
                ) : (
                  <span className="text-xs text-faint">{unplacedText[row.unplaced]}</span>
                )}
              </Hint>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
