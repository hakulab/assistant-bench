// @vitest-environment jsdom
import { cleanup, render as renderInDom, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderToString } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, test } from 'vitest';

import { VotesBoard } from '@/components/boards/VotesBoard';
import { Forest } from '@/components/site/Forest';
import { roundRows } from '@/lib/forest';
import { boardLabels } from '@/lib/method';
import { displayVoteScores, NET_DOMAIN } from '@/lib/ranking';
import type { PassRate } from '@/lib/report';
import type { VotesReport } from '@/lib/reports';
import { reportNames } from '@/lib/systems';
import { FIXTURE_NAMES, readReport, shownSlugs } from '@/test/fixture';
import { stubPlotFrame } from '@/test/plot';
import { trackDrawing, type TrackDrawing } from '@/test/track';

async function load(name: 'report' | 'report-early' = 'report'): Promise<VotesReport> {
  return readReport(name, 'votes');
}

const PASS_RATES: Record<string, PassRate | null> = {
  'acme-mini': { rate: 0.9, lower: 0.6, upper: 1 },
  'acme-flash': { rate: 0.75, lower: 0.45, upper: 0.95 },
  'acme-pro': { rate: 0.5, lower: 0.2, upper: 0.8 },
  'acme-small': { rate: 0.25, lower: 0.05, upper: 0.55 },
  'acme-large': { rate: 0, lower: 0, upper: 0.3 },
  'acme-tiny': null,
};

/**
 * Loads the round with the pass rates that a family with task-test rewards reports, where none of
 * `acme-tiny`'s outputs has a reward.
 */
async function loadTested(): Promise<VotesReport> {
  const round = await load();
  for (const standing of round.results.standings) {
    standing.pass_rate = PASS_RATES[standing.system];
  }
  return round;
}

const BOARD = '/writing/arena/';

const CASES = boardLabels({ render: 'text' });
const DIFFS = boardLabels({ render: 'diff' });

function render(round: VotesReport, names?: Record<string, string>, labels = CASES): string {
  const reversed = { ...round.results, standings: round.results.standings.toReversed() };
  const systems = names
    ? Object.fromEntries(
        Object.entries(names).map(([id, display_name]) => [
          id,
          { display_name, fingerprint: null },
        ]),
      )
    : round.systems;
  const { container, unmount } = renderInDom(
    <VotesBoard base={BOARD} round={{ ...round, systems, results: reversed }} labels={labels} />,
  );
  const html = container.innerHTML;
  unmount();
  return html;
}

// A tag, whose quoted attribute values may hold `>`.
const text = (html: string) =>
  html.replace(/<(?:[^>"']|"[^"]*"|'[^']*')*>/g, ' ').replace(/\s+/g, ' ');

const head = (html: string) => html.slice(html.indexOf('<thead'), html.indexOf('</thead>'));

const parse = (html: string) => new DOMParser().parseFromString(html, 'text/html');

/** Each drawn row's score track, keyed by the system name it links. */
const tracks = (html: string): Record<string, TrackDrawing> =>
  Object.fromEntries(
    [...parse(html).querySelectorAll('tbody tr')]
      .filter((row) => row.querySelector('[data-slot="score-track"]'))
      .map((row) => [row.querySelector('a')?.textContent ?? '', trackDrawing(row)]),
  );

/** The round summary's figures as `[label, value]`, read as the page shows them. */
const stats = (html: string) =>
  [...parse(html).querySelectorAll('dl > div')].map((stat) => [
    stat.querySelector('dt')?.textContent,
    stat.querySelector('dd')?.textContent,
  ]);

const statHints = (html: string) =>
  [...parse(html).querySelectorAll('dl [aria-haspopup="dialog"]')].map((hint) => hint.textContent);

const legend = (html: string) =>
  text(/<ul aria-label="Legend"[^>]*>([\s\S]*?)<\/ul>/.exec(html)?.[1] ?? '').trim();

describe('VotesBoard', () => {
  beforeEach(() => {
    stubPlotFrame();
    window.history.replaceState(null, '', '/');
  });
  afterEach(cleanup);

  test('draws the expected net board', async () => {
    const round = await load();
    const html = render(round);

    expect(text(html)).toContain('Expected net points per 100 comparisons against Acme Large.');
    expect(text(html)).toContain('Unranked : Acme Edge, Acme Nano');
    expect(text(html)).toContain('Acme Pro Preliminary 6');
    expect(text(html)).not.toContain('Effective votes');
    expect(head(html)).not.toContain('Score interval');
  });

  test('draws the labels and settings of the round it shows', async () => {
    const earlier = await load('report-early');
    const current = await load();
    earlier.systems['acme-pro'].display_name = 'Historical Pro';
    current.systems['acme-pro'].display_name = 'Current Pro';
    earlier.results.method.l2_penalty = 0.05;
    const draw = (round: VotesReport) =>
      renderToString(<VotesBoard base={BOARD} round={round} labels={CASES} />);

    const historical = draw(earlier);

    const historicalRow = [...parse(historical).querySelectorAll('tbody tr')].find((row) =>
      row.querySelector(`a[href="${BOARD}acme-pro/"]`),
    );
    expect(historicalRow?.textContent).toContain('Historical Pro');
    expect(text(historical)).not.toContain('Current Pro');
    expect(text(historical)).toContain('L2 penalty of 0.05');

    const latest = draw(current);

    const currentRow = [...parse(latest).querySelectorAll('tbody tr')].find((row) =>
      row.querySelector(`a[href="${BOARD}acme-pro/"]`),
    );
    expect(currentRow?.textContent).toContain('Current ProPreliminary');
    expect(text(latest)).not.toContain('Historical Pro');
    expect(text(latest)).toContain('L2 penalty of 0.01');
  });

  test('starts in score order and sorts systems in both directions', async () => {
    const round = await load();
    round.results.standings.reverse();
    const user = userEvent.setup();

    const { container } = renderInDom(<VotesBoard base={BOARD} round={round} labels={CASES} />);
    const table = container.querySelector('table');
    const systems = () =>
      [...(table?.querySelectorAll('tbody a') ?? [])].map((link) =>
        link.getAttribute('href')?.slice(BOARD.length, -1),
      );
    const scoreHeader = screen.getByRole('button', { name: 'Score' }).closest('th');
    const systemButton = screen.getByRole('button', { name: 'System' });
    const systemHeader = systemButton.closest('th');

    expect(systems()).toEqual([
      'acme-pro',
      'acme-large',
      'acme-small',
      'acme-flash',
      'acme-mini',
      'acme-tiny',
    ]);
    expect(scoreHeader?.getAttribute('aria-sort')).toBe('descending');

    await user.click(systemButton);

    const alphabetical = [
      'acme-flash',
      'acme-large',
      'acme-mini',
      'acme-pro',
      'acme-small',
      'acme-tiny',
    ];
    expect(systems()).toEqual(alphabetical);
    expect(systemHeader?.getAttribute('aria-sort')).toBe('ascending');
    expect(scoreHeader?.hasAttribute('aria-sort')).toBe(false);

    await user.click(systemButton);

    expect(systems()).toEqual(alphabetical.toReversed());
    expect(systemHeader?.getAttribute('aria-sort')).toBe('descending');
  });

  test('shows the vote counts', async () => {
    const html = render(await load());

    expect(stats(html)).toEqual([['Votes', '315 from 7 voters · 30 cases, 42 left out']]);
    expect(statHints(html)).toEqual(['42 left out']);
    expect(parse(html).querySelector('time')?.getAttribute('datetime')).toBe(
      '2026-10-21T18:00:00Z',
    );
  });

  test.each([
    ['text', 'Gate failures', 'output'],
    ['diff', 'Failed tests', 'solution'],
  ] as const)(
    'labels the gate failures and the cost of a %s family',
    async (output, gateFailures, unit) => {
      const html = render(await load(), FIXTURE_NAMES, boardLabels({ render: output }));

      expect(text(head(html))).toContain(`${gateFailures} What ${gateFailures} means`);
      expect(text(html)).toContain(`Mean cost per ${unit}`);
      expect(text(html)).toContain(`Cost / ${unit}`);
    },
  );

  test('leaves out the left-out count when the round has none', async () => {
    const round = await load();
    round.results.dropped_votes = 0;

    const html = render(round);

    expect(stats(html)[0]).toEqual(['Votes', '315 from 7 voters · 30 cases']);
  });

  test('shows a dash for a system with no both-bad rate', async () => {
    const html = render(await load());

    expect(text(html)).toMatch(/Acme Tiny Preliminary [^%]*? 0 – /);
  });

  test('keys the legend to the marks the board draws', async () => {
    const html = render(await load());

    expect(legend(html)).toBe('Preliminary');
  });

  test('marks the reference and preliminary systems', async () => {
    const html = render(await load());
    const tbody = parse(html).querySelector('tbody')?.innerHTML ?? '';

    const marked = (status: string) =>
      [...text(tbody).matchAll(new RegExp(`(Acme [A-Z][a-z]+) ${status} `, 'g'))].map((m) => m[1]);

    expect(marked('Reference')).toEqual(['Acme Large']);
    expect(marked('Preliminary')).toEqual([
      'Acme Pro',
      'Acme Small',
      'Acme Flash',
      'Acme Mini',
      'Acme Tiny',
    ]);
  });

  test('names the unranked systems after the table, sorted by display name', async () => {
    const html = render(await load(), { ...FIXTURE_NAMES, 'acme-edge': 'Acme Zeta' });

    expect(text(html)).toContain('Unranked : Acme Nano, Acme Zeta');
  });

  test("groups the digits of each system's vote count", async () => {
    const round = await load();
    round.results.standings[0].votes = 1234;

    const row = [...parse(render(round)).querySelectorAll('tbody tr')].find((item) =>
      item.textContent.includes('Acme Pro'),
    );

    expect([...(row?.querySelectorAll('td') ?? [])].map((cell) => cell.textContent)).toContain(
      '1,234',
    );
  });

  test("labels and titles each system's point with its display name and score", async () => {
    const html = render(await load());

    const summary = 'Acme Pro: 6';
    const point = parse(html).querySelector(`[role="img"][aria-label="${summary}"]`);
    expect(point?.getAttribute('title')).toBe(summary);
    expect(point?.querySelector('[data-slot="score-track"]')).not.toBeNull();
  });

  test.each(['all', 'message'])(
    'shows display names wherever the %s board names a system',
    async (category) => {
      const round = await load();
      Object.assign(round.results.standings[0], { mean_cost_usd: null, cost_gap: 'unpriced' });
      window.history.replaceState(null, '', `/?category=${category}`);

      const html = render(round);

      expect(text(html)).toContain(`leaving out ${FIXTURE_NAMES['acme-pro']} (unpriced)`);
      expect(shownSlugs(html)).toEqual([]);
    },
  );

  test('names unreported usage when the cost scatter leaves out a system', async () => {
    const round = await load();
    Object.assign(round.results.standings[0], { mean_cost_usd: null, cost_gap: 'unreported' });

    const html = render(round);

    expect(text(html)).toContain(', leaving out Acme Pro (usage unreported) Median latency');
  });

  test('counts the single voter of an early round', async () => {
    const html = render(await load('report-early'));

    expect(stats(html)[0]).toEqual(['Votes', '33 from 1 voter · 30 cases, 2 left out']);
  });

  test('leaves out the cost chart when no system is priced', async () => {
    const round = await load();
    for (const standing of round.results.standings) {
      standing.mean_cost_usd = null;
    }

    const html = render(round);

    expect(text(html)).not.toContain('Mean cost per output');
    expect(text(html)).toContain('Median latency');
  });

  test('leaves out the latency chart and dashes the latency when no system is timed', async () => {
    const round = await load();
    for (const standing of round.results.standings) {
      standing.latency_sec = null;
    }

    const html = render(round);

    expect(text(html)).not.toContain('Median latency');
    expect(text(html)).toContain('Mean cost per output');
    expect(text(html)).toMatch(/Acme Pro [\d,.]+ \$[\d.]+ – /);
  });

  test('drops the rank column in a category and marks the columns that stay family-wide', async () => {
    window.history.replaceState(null, '', '/?category=message');

    const header = parse(render(await load())).querySelector('thead');
    for (const axis of header?.querySelectorAll('[aria-hidden="true"]') ?? []) {
      axis.remove();
    }

    expect(text(header?.innerHTML ?? '')).toBe(
      ' System Point score Score Votes What Votes means Both bad all categories What Both bad means Gate failures all categories What Gate failures means ',
    );
  });

  test('replaces the gate column with a family-wide pass rate for a tested family', async () => {
    window.history.replaceState(null, '', '/?category=message');

    const header = parse(render(await loadTested(), undefined, DIFFS)).querySelector('thead');
    for (const axis of header?.querySelectorAll('[aria-hidden="true"]') ?? []) {
      axis.remove();
    }

    expect(text(header?.innerHTML ?? '')).toBe(
      ' System Point score Score Votes What Votes means Both bad all categories What Both bad means Pass rate all categories What Pass rate means ',
    );
  });

  test('sorts a tested family by pass rate with its interval, highest first and missing last', async () => {
    const { container } = renderInDom(
      <VotesBoard base={BOARD} round={await loadTested()} labels={DIFFS} />,
    );
    const rows = () =>
      [...(container.querySelector('table')?.querySelectorAll('tbody tr') ?? [])].map((row) => [
        row.querySelector('a')?.getAttribute('href')?.slice(BOARD.length, -1),
        text(row.lastElementChild?.innerHTML ?? '').trim(),
      ]);

    await userEvent.setup().click(screen.getByRole('button', { name: 'Pass rate' }));

    expect(rows()).toEqual([
      ['acme-mini', '90% 60–100%'],
      ['acme-flash', '75% 45–95%'],
      ['acme-pro', '50% 20–80%'],
      ['acme-small', '25% 5–55%'],
      ['acme-large', '0% 0–30%'],
      ['acme-tiny', '–'],
    ]);
  });

  test('shows the family board for a category the round does not have', async () => {
    window.history.replaceState(null, '', '/?category=missing');

    const html = render(await load());

    expect(text(head(html))).toMatch(/^ Rank What Rank means System /);
    expect(text(html)).toContain('1 Acme Pro Preliminary 6 98');
  });

  test('labels each category board, header, and filter option in report order', async () => {
    const round = await load();
    round.results.categories.reverse();
    const html = render(round);
    const document = parse(html);
    const options = [...document.querySelectorAll('select')]
      .map((select) =>
        [...select.querySelectorAll('option')].map((option) => text(option.innerHTML).trim()),
      )
      .find((labels) => labels.includes('All categories'));
    const categoryTable = [...document.querySelectorAll('table')][1];
    const headers = [...categoryTable.querySelectorAll('thead th')].map((cell) =>
      text(cell.innerHTML).trim(),
    );
    const captions = [...document.querySelectorAll('figcaption')].map((caption) =>
      text(caption.innerHTML).trim(),
    );

    expect(options).toEqual(['All categories', 'Reply', 'Message', 'Docs']);
    expect(headers).toEqual(['System', 'Reply', 'Message', 'Docs']);
    expect(captions.filter((caption) => caption.includes('votes'))).toEqual([
      expect.stringMatching(/^Reply\b/),
      expect.stringMatching(/^Message\b/),
      expect.stringMatching(/^Docs\b/),
    ]);
    expect(text(html)).not.toMatch(/\breply\b|\bmessage\b|\bdocs\b/);
  });

  test('keeps the category ID in the search parameter while the option shows the label', async () => {
    const report = await load();
    const categoryBoard = report.results.categories.find((board) => board.category === 'message');
    if (categoryBoard === undefined) {
      throw new Error('the fixture has a message category');
    }
    categoryBoard.standings = [{ ...categoryBoard.standings[0], score: 0.75 }];
    const { family, round, results, systems, closed_at } = report;
    const user = userEvent.setup();
    renderInDom(
      <VotesBoard
        base={BOARD}
        round={{ family, round, results, systems, closed_at }}
        labels={CASES}
      />,
    );
    const select = screen.getByLabelText<HTMLSelectElement>('Category');

    await user.selectOptions(select, 'message');

    expect(new URLSearchParams(window.location.search).get('category')).toBe('message');
    const selected = render(report);
    expect(text(head(selected))).toMatch(/^ System /);
    expect(text(parse(selected).querySelector('tbody')?.innerHTML ?? '')).toContain('75');

    const aggregate = screen.getByRole<HTMLOptionElement>('option', { name: 'All categories' });
    await user.selectOptions(select, aggregate.value);

    expect(window.location.search).toBe('');
    expect(text(head(render(report)))).toMatch(/^ Rank What Rank means System /);
  });

  test('resets rank sorting to score descending when switching to an unranked category', async () => {
    const report = await load();
    const user = userEvent.setup();
    renderInDom(<VotesBoard base={BOARD} round={report} labels={CASES} />);
    const leaderboard = within(screen.getAllByRole('table')[0]);

    const rankButton = leaderboard.getByRole('button', { name: 'Rank' });
    await user.click(rankButton);
    await user.click(rankButton);
    expect(leaderboard.getByRole('columnheader', { name: /Rank/ }).getAttribute('aria-sort')).toBe(
      'descending',
    );

    await user.selectOptions(screen.getByLabelText<HTMLSelectElement>('Category'), 'message');

    expect(leaderboard.queryByRole('columnheader', { name: /Rank/ })).toBeNull();
    expect(
      leaderboard.getByRole('columnheader', { name: /^Score/ }).getAttribute('aria-sort'),
    ).toBe('descending');
    const firstRow = leaderboard.getAllByRole('row')[1];
    expect(firstRow.textContent).toContain('Acme Pro');
  });

  test('allows Shift+click multi-sort after sorting by rank and switching to an unranked category', async () => {
    const report = await load();
    const messageBoard = report.results.categories.find((board) => board.category === 'message');
    if (messageBoard === undefined) {
      throw new Error('Expected the message category board');
    }
    for (const row of messageBoard.standings) {
      if (row.system === 'acme-small' || row.system === 'acme-flash') {
        row.score = 0.05;
      }
    }
    const user = userEvent.setup();
    renderInDom(<VotesBoard base={BOARD} round={report} labels={CASES} />);
    const leaderboard = within(screen.getAllByRole('table')[0]);

    await user.click(leaderboard.getByRole('button', { name: 'Rank' }));
    await user.selectOptions(screen.getByLabelText<HTMLSelectElement>('Category'), 'message');

    const systemButton = leaderboard.getByRole('button', { name: 'System' });
    await user.keyboard('{Shift>}');
    await user.click(systemButton);
    await user.keyboard('{/Shift}');

    expect(
      leaderboard.getByRole('columnheader', { name: /^Score/ }).getAttribute('aria-sort'),
    ).toBe('descending');
    expect(
      leaderboard.getByRole('columnheader', { name: /^System/ }).getAttribute('aria-sort'),
    ).toBe('ascending');
    const names = () =>
      leaderboard
        .getAllByRole('row')
        .slice(1)
        .map((row) => row.querySelector('a')?.textContent);
    expect(names().indexOf('Acme Flash')).toBeLessThan(names().indexOf('Acme Small'));

    await user.keyboard('{Shift>}');
    await user.click(systemButton);
    await user.keyboard('{/Shift}');

    expect(
      leaderboard.getByRole('columnheader', { name: /^System/ }).getAttribute('aria-sort'),
    ).toBe('descending');
    expect(names().indexOf('Acme Small')).toBeLessThan(names().indexOf('Acme Flash'));
  });

  test.each([
    ['all', 'text', 'text', '6', load, '98 votes, both bad 8%, gate failures 0%.'],
    [
      'message',
      'text',
      'text',
      '−1',
      load,
      '33 votes, both bad 8%, gate failures 0% across all categories.',
    ],
    ['all', 'diff', 'diff', '6', load, '98 votes, both bad 8%, failed tests 0%.'],
    [
      'all',
      'tested diff',
      'diff',
      '6',
      loadTested,
      '98 votes, both bad 8%, pass rate 50% (20–80%).',
    ],
  ] as const)(
    "opens a system's votes and rates from its score on the %s board of a %s family",
    async (category, _family, output, score, loadRound, details) => {
      window.history.replaceState(null, '', `/?category=${category}`);
      renderInDom(
        <VotesBoard
          base={BOARD}
          round={await loadRound()}
          labels={boardLabels({ render: output })}
        />,
      );

      await userEvent.setup().click(screen.getByRole('button', { name: score }));

      expect((await screen.findByRole('dialog', { name: 'Acme Pro' })).textContent).toContain(
        details,
      );
    },
  );

  test.each(['report', 'report-early'] as const)(
    'draws each system of the %s fixture as the static forest draws it',
    async (fixture) => {
      const round = await load(fixture);
      const results = displayVoteScores(round.results);
      const forest = renderToString(
        <Forest
          caption="Example"
          domain={NET_DOMAIN}
          rows={roundRows(() => '/', results, reportNames(round.systems))}
        />,
      );

      const board = tracks(render(round));

      expect(Object.keys(board)).not.toEqual([]);
      expect(board).toEqual(
        Object.fromEntries(
          Object.entries(tracks(forest)).filter(([name]) => Object.hasOwn(board, name)),
        ),
      );
    },
  );

  test('keeps every category row and the systems only the category ranks', async () => {
    const round = await load();
    const message = round.results.categories.find((board) => board.category === 'message');
    const refit = message?.standings.find((item) => item.system === 'acme-mini');
    if (!message || !refit) {
      throw new Error('the fixture refits acme-mini in message');
    }
    refit.system = 'acme-edge';
    message.unranked = ['acme-nano'];
    window.history.replaceState(null, '', '/?category=message');

    const html = render(round);

    expect(text(html)).toContain('Acme Edge Preliminary −52 31 – –');
    expect(html).not.toContain(`href="${BOARD}acme-edge/"`);
    expect(text(html)).toContain('Acme Mini −47 36 votes no votes −29 36 votes');
    expect(text(html)).toContain('Acme Edge unranked −52 31 votes no votes Score');
  });
});
