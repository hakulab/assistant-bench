// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, test } from 'vitest';

import { Forest } from '@/components/site/Forest';
import { forestDomain, forestTicks, roundRows } from '@/lib/forest';
import { formatScore } from '@/lib/format';
import { reportNames } from '@/lib/systems';
import { readReport } from '@/test/fixture';
import { trackDrawing } from '@/test/track';

const estimate = (score: number) => ({ score });

describe('Forest', () => {
  afterEach(cleanup);

  test('draws settled and preliminary dots, a score interval, an arrowhead below the axis, the anchor rule, and a gridline under each axis label', () => {
    const domain: [number, number] = [400, 1100];
    const grid = ['0%', '14.29%', '28.57%', '42.86%', '57.14%', '71.43%', '85.71%', '100%'];

    const { container } = render(
      <Forest
        caption="Example"
        domain={domain}
        anchorScore={1000}
        rows={[
          {
            system: 'settled',
            name: 'settled',
            estimate: { score: 1000, interval: { lower: 950, upper: 1050 } },
            preliminary: false,
          },
          {
            system: 'preliminary',
            name: 'preliminary',
            estimate: estimate(900),
            preliminary: true,
          },
          { system: 'cut', name: 'cut', estimate: estimate(233), preliminary: false },
          { system: 'new', name: 'new', unplaced: 'no-votes' },
        ]}
      />,
    );

    const drawings = [...container.querySelectorAll('tbody tr')].map(trackDrawing);
    const labels = [...container.querySelectorAll<HTMLElement>('thead [aria-hidden] span')];

    expect(drawings).toEqual([
      {
        dot: 'filled',
        arrows: [],
        dotAt: '85.71%',
        ruleAt: '85.71%',
        gridAt: grid,
        interval: ['78.57%', '14.29%'],
      },
      {
        dot: 'hollow',
        arrows: [],
        dotAt: '71.43%',
        ruleAt: '85.71%',
        gridAt: grid,
        interval: null,
      },
      {
        dot: 'none',
        arrows: ['start'],
        dotAt: null,
        ruleAt: '85.71%',
        gridAt: grid,
        interval: null,
      },
      { dot: 'none', arrows: [], dotAt: null, ruleAt: '85.71%', gridAt: grid, interval: null },
    ]);
    expect(labels.map((label) => [label.textContent, label.style.left])).toEqual(
      forestTicks(domain).map((tick, index) => [formatScore(tick), grid[index]]),
    );
  });

  test('labels near-tied scores at their displayed precision', async () => {
    const report = await readReport('report', 'votes');
    report.results.standings.forEach((standing, index) => {
      standing.score = 1000 + index / 100;
    });
    const rows = roundRows(
      () => '/',
      report.results,
      reportNames(report.systems),
      report.results.rules,
    );

    const { container } = render(
      <Forest
        caption="Near-tied scores"
        domain={forestDomain(report.results.standings)}
        rows={rows}
      />,
    );

    const labels = [...container.querySelectorAll('thead [aria-hidden] span')].map(
      (label) => label.textContent,
    );
    expect(new Set(labels).size).toBe(labels.length);
    expect(container.querySelector('tbody')?.textContent).toContain('Acme Large');
    expect(container.querySelector('tbody')?.textContent).toContain('Acme Small');
  });

  test("opens a row's point score from its score", async () => {
    render(
      <Forest
        caption="Example"
        domain={[400, 1100]}
        rows={[
          {
            system: 'pro',
            name: 'Acme Pro',
            estimate: estimate(1004),
            preliminary: true,
          },
        ]}
      />,
    );

    await userEvent.setup().click(screen.getByRole('button', { name: '1,004' }));

    expect((await screen.findByRole('dialog', { name: 'Acme Pro' })).textContent).toContain(
      'Point score 1,004, preliminary.',
    );
  });
});
