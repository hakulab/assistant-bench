// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, test } from 'vitest';

import { Forest } from '@/components/site/Forest';
import { forestTicks, roundRows } from '@/lib/forest';
import { formatScore } from '@/lib/format';
import { displayVoteScores, NET_DOMAIN } from '@/lib/ranking';
import { reportNames } from '@/lib/systems';
import { readReport } from '@/test/fixture';
import { trackDrawing } from '@/test/track';

const estimate = (score: number) => ({ score });

describe('Forest', () => {
  afterEach(cleanup);

  test('draws settled and preliminary dots and a gridline under each axis label', () => {
    const grid = ['0%', '25%', '50%', '75%', '100%'];

    const { container } = render(
      <Forest
        caption="Example"
        domain={NET_DOMAIN}
        rows={[
          {
            system: 'settled',
            name: 'settled',
            estimate: estimate(50),
            preliminary: false,
          },
          {
            system: 'preliminary',
            name: 'preliminary',
            estimate: estimate(-25),
            preliminary: true,
          },
          { system: 'new', name: 'new', unplaced: 'no-votes' },
        ]}
      />,
    );

    const drawings = [...container.querySelectorAll('tbody tr')].map(trackDrawing);
    const labels = [...container.querySelectorAll<HTMLElement>('thead [aria-hidden] span')];

    expect(drawings).toEqual([
      { dot: 'filled', dotAt: '75%', gridAt: grid },
      { dot: 'hollow', dotAt: '37.5%', gridAt: grid },
      { dot: 'none', dotAt: null, gridAt: grid },
    ]);
    expect(labels.map((label) => [label.textContent, label.style.left])).toEqual(
      forestTicks(NET_DOMAIN).map((tick, index) => [formatScore(tick), grid[index]]),
    );
  });

  test('labels near-tied scores at their displayed precision', async () => {
    const report = await readReport('report', 'votes');
    report.results.standings.forEach((standing, index) => {
      standing.score = 0.1 + index / 1000;
    });
    const rows = roundRows(
      () => '/',
      displayVoteScores(report.results),
      reportNames(report.systems),
    );

    const { container } = render(
      <Forest caption="Near-tied scores" domain={NET_DOMAIN} rows={rows} />,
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
        domain={NET_DOMAIN}
        rows={[
          {
            system: 'pro',
            name: 'Acme Pro',
            estimate: estimate(42),
            preliminary: true,
          },
        ]}
      />,
    );

    await userEvent.setup().click(screen.getByRole('button', { name: '42' }));

    expect((await screen.findByRole('dialog', { name: 'Acme Pro' })).textContent).toContain(
      'Point score 42, preliminary.',
    );
  });
});
