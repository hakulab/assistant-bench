import { describe, expect, test } from 'vitest';

import {
  forestTicks,
  labelledTicks,
  legendMarks,
  roundRows,
  sparseTicks,
  unionMarks,
  unmeasuredRows,
  type ForestRow,
  type LegendMark,
} from '@/lib/forest';
import { NET_DOMAIN } from '@/lib/ranking';
import { reportNames } from '@/lib/systems';
import { readReport } from '@/test/fixture';

const estimate = (score: number) => ({ score });

describe('forestTicks', () => {
  test('keeps both ends of an axis that sits off the round step', () => {
    expect(forestTicks([-100, 100])).toEqual([-100, -50, 0, 50, 100]);
  });
});

describe('sparseTicks', () => {
  test('labels both ends', () => {
    expect(sparseTicks(NET_DOMAIN)).toEqual([-100, 100]);
  });
});

describe('labelledTicks', () => {
  test.each<[[number, number], number, number[]]>([
    [NET_DOMAIN, 160, [-100, 100]],
    [[-100, 100], 160, [-100, 100]],
  ])(
    'labels every tick of %j from %i px, 40 px a narrowest interval, and only the sparse ones below',
    (domain, width, sparse) => {
      const ticks = [labelledTicks(domain, width), labelledTicks(domain, width - 1)];

      expect(ticks).toEqual([forestTicks(domain), sparse]);
    },
  );
});

describe('roundRows', () => {
  test("orders and links measured standings, then only the report's unranked systems", async () => {
    const report = await readReport('report', 'votes');
    const { standings, unranked } = report.results;

    const rows = roundRows(
      (system) => `/board/${system}/`,
      { standings: standings.toReversed(), unranked: unranked.toReversed() },
      reportNames(report.systems),
    );

    expect(rows.map((row) => [row.system, 'unplaced' in row ? row.unplaced : row.href])).toEqual([
      ['acme-pro', '/board/acme-pro/'],
      ['acme-large', '/board/acme-large/'],
      ['acme-small', '/board/acme-small/'],
      ['acme-flash', '/board/acme-flash/'],
      ['acme-mini', '/board/acme-mini/'],
      ['acme-tiny', '/board/acme-tiny/'],
      ['acme-edge', 'unranked'],
      ['acme-nano', 'unranked'],
    ]);
  });
});

describe('unmeasuredRows', () => {
  test('labels each row by display name and orders the rows by it', () => {
    const names = { 'acme-a': 'Zenith', 'acme-b': 'Apex' };

    const rows = unmeasuredRows(['acme-a', 'acme-b'], names);

    expect(rows.map((row) => [row.system, row.name])).toEqual([
      ['acme-b', 'Apex'],
      ['acme-a', 'Zenith'],
    ]);
  });
});

describe('legendMarks', () => {
  const row = (score: number, preliminary = false): ForestRow => ({
    system: 'acme-pro',
    name: 'Acme Pro',
    estimate: estimate(score),
    preliminary,
  });

  test.each<[string, ForestRow, LegendMark[]]>([
    ['a settled score', row(42), ['score']],
    ['a preliminary score apart from a settled one', row(9, true), ['preliminary']],
    [
      'no measured mark for an unmeasured system',
      { system: 'acme-large', name: 'Acme Large', unplaced: 'no-votes' },
      [],
    ],
    [
      'no measured mark for an unranked system',
      { system: 'acme-edge', name: 'Acme Edge', unplaced: 'unranked' },
      [],
    ],
  ])('names %s', (_, drawn, marks) => {
    expect(legendMarks([drawn])).toEqual(marks);
  });
});

describe('unionMarks', () => {
  test("keeps every plot's marks once, in legend order", () => {
    expect(unionMarks([['preliminary'], ['score', 'preliminary'], []])).toEqual([
      'score',
      'preliminary',
    ]);
  });
});
