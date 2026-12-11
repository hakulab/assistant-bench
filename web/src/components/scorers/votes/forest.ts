import { roundRows, unmeasuredRows, type ForestRow } from '@/lib/forest';
import { displayVoteScores, NET_DOMAIN } from '@/lib/ranking';
import { currentReport, systemPath, type VotesFamily } from '@/lib/reports';
import { reportNames } from '@/lib/systems';

/** A voted family's home panel rows and axis: its latest round, or its systems before one. */
export function panelForest(family: VotesFamily): {
  rows: ForestRow[];
  caption: string;
  domain: [number, number];
} {
  const report = currentReport(family);
  if (!report) {
    return {
      rows: unmeasuredRows(family.config.systems, family.systemNames),
      caption: `${family.title} systems, none measured yet`,
      domain: NET_DOMAIN,
    };
  }

  const results = displayVoteScores(report.results);
  return {
    rows: roundRows((system) => systemPath(family, system), results, reportNames(report.systems)),
    caption: `${family.title} net points per 100 comparisons`,
    domain: NET_DOMAIN,
  };
}
