import { useMemo } from 'react';

import { Filter } from '@/components/boards/Filter';
import { DotRangePlot } from '@/components/charts/DotRangePlot';
import { Disclosure } from '@/components/site/Disclosure';
import { note, Section, stack } from '@/components/site/PageParts';
import { Hint } from '@/components/site/Term';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { checkRuleLabels } from '@/lib/check-rules';
import { decisionNote } from '@/lib/decision';
import { formatCount, formatPercent, formatPercentRange, MISSING } from '@/lib/format';
import { terms } from '@/lib/glossary';
import { byCheckersPassRate } from '@/lib/ranking';
import type { CheckersReport } from '@/lib/reports';
import { reportNames, systemName } from '@/lib/systems';
import { useCategory } from '@/lib/use-category';

const RATE_DOMAIN: [number, number] = [0, 1];
const wide = 'max-md:hidden';

export function CheckersBoard({ round: { systems, results } }: { round: CheckersReport }) {
  const names = useMemo(() => reportNames(systems), [systems]);
  const [category, filter] = useCategory(results.categories.map((board) => board.category));
  const family = category === null;
  const rows = useMemo(
    () =>
      (family
        ? results.standings
        : (results.categories.find((board) => board.category === category)?.standings ?? [])
      )
        .map((row) => ({ ...row, name: systemName(names, row.system) }))
        .toSorted(byCheckersPassRate),
    [family, results, category, names],
  );

  return (
    <div className={stack}>
      <div className="flex flex-col gap-4">
        {filter && <Filter {...filter} />}
        <DotRangePlot
          rows={rows.map((row) => ({
            label: row.name,
            value: row.pass_rate.rate,
            range: row.pass_rate,
          }))}
          label="Strict case pass rate with its 95% interval"
          format="percent"
          domain={RATE_DOMAIN}
        />
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>System</TableHead>
              <TableHead numeric>Pass rate</TableHead>
              <TableHead numeric>
                <Hint term={terms.casePassInterval} />
              </TableHead>
              <TableHead numeric className={wide}>
                Cases
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => (
              <TableRow key={row.system}>
                <TableCell className="font-medium text-balance whitespace-normal sm:whitespace-nowrap">
                  {row.name}
                </TableCell>
                <TableCell numeric>{formatPercent(row.pass_rate.rate)}</TableCell>
                <TableCell numeric>{formatPercentRange(row.pass_rate)}</TableCell>
                <TableCell numeric className={wide}>
                  {formatCount(row.cases)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {family && results.standings.length > 1 && (
          <p className={`${note} text-balance`}>
            {decisionNote(results.decision, rows, names, {
              figure: 'strict case pass rate',
              test: 'a paired sign test over shared cases',
            })}
          </p>
        )}
      </div>
      {results.prompt_effects.length > 0 && (
        <Section title="Prompt effect">
          <p className={note}>
            Prompted minus bare pass rate across all paired cases. These descriptive differences do
            not establish significance. A missing interval means the paired case bootstrap could not
            estimate variation.
          </p>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Pair</TableHead>
                <TableHead numeric>Difference</TableHead>
                <TableHead numeric>95% interval</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {results.prompt_effects.map((pair) => (
                <TableRow key={pair.bare}>
                  <TableCell className="whitespace-normal">
                    {systemName(names, pair.bare)}
                    <span className="block text-xs text-muted-foreground">
                      {systemName(names, pair.prompted)}
                    </span>
                  </TableCell>
                  <TableCell numeric>{formatPercent(pair.delta)}</TableCell>
                  <TableCell numeric>
                    {pair.interval ? formatPercentRange(pair.interval) : MISSING}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Section>
      )}
      {results.rules.length > 0 && (
        <Section title="Rule diagnostics">
          <p className={note}>
            Only applicable cases enter each rule&apos;s denominator. Every applicable case has one
            response, including failures. These rates do not contribute partial credit to the
            ranking.
          </p>
          <div className="flex flex-col gap-3">
            {results.standings.map(({ system }) => (
              <Disclosure key={system} summary={systemName(names, system)}>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Rule</TableHead>
                      <TableHead numeric>Passed / responses</TableHead>
                      <TableHead numeric>Cases</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {results.rules
                      .filter((row) => row.system === system)
                      .map((row) => (
                        <TableRow key={row.rule}>
                          <TableCell className="whitespace-normal">
                            {checkRuleLabels[row.rule]}
                          </TableCell>
                          <TableCell numeric>
                            {formatCount(row.passed_responses)} /{' '}
                            {formatCount(row.applicable_responses)}
                          </TableCell>
                          <TableCell numeric>{formatCount(row.applicable_cases)}</TableCell>
                        </TableRow>
                      ))}
                  </TableBody>
                </Table>
              </Disclosure>
            ))}
          </div>
        </Section>
      )}
    </div>
  );
}
