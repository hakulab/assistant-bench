// @vitest-environment jsdom
import * as Plot from '@observablehq/plot';
import { cleanup, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';

import { CategoryForests } from '@/components/charts/CategoryForests';
import {
  ForestPlot,
  forestPlotHeight,
  forestPlotOptions,
  type ForestPlotRow,
} from '@/components/charts/ForestPlot';
import type { Category } from '@/lib/categories';
import { NET_DOMAIN } from '@/lib/ranking';
import type { CategoryBoard, CategoryStanding } from '@/lib/report';
import { stubPlotFrame } from '@/test/plot';

const refit = (system: string, score: number) => ({ system, score, votes: 40 });

const frame = { width: 600, measure: (text: string) => text.length * 7 };

function draw(
  rows: ForestPlotRow[],
  domain: [number, number] = NET_DOMAIN,
  labels = rows.map((row) => row.label),
  unranked: string[] = [],
): Element {
  return Plot.plot({
    ...forestPlotOptions({ rows, labels, unranked, domain }, frame),
    width: frame.width,
    height: forestPlotHeight(labels),
  });
}

describe('forestPlotOptions', () => {
  test('draws every refit as a hollow preliminary point', () => {
    const svg = draw([
      { label: 'top', refit: refit('top', 40) },
      { label: 'low', refit: refit('low', -20) },
    ]);

    const points = [...svg.querySelectorAll('g[aria-label="dot"] circle')];

    expect(
      points.map(
        (point) => point.getAttribute('fill') ?? point.parentElement?.getAttribute('fill'),
      ),
    ).toEqual(['var(--background)', 'var(--background)']);
  });

  test('names why a row without a point is empty', () => {
    const svg = draw(
      [{ label: 'top', refit: refit('top', 40) }],
      NET_DOMAIN,
      ['top', 'silent', 'loose'],
      ['loose'],
    );

    const y = (element: Element | null | undefined) =>
      /translate\([^,]+,(-?[\d.]+)/.exec(element?.getAttribute('transform') ?? '')?.[1];
    const rows = Object.fromEntries(
      [...svg.querySelectorAll('g[aria-label="y-axis tick label"] text')].map((tick) => [
        tick.textContent,
        y(tick),
      ]),
    );
    const notes = [...svg.querySelectorAll('g[aria-label="text"] text')].map((note) => [
      note.textContent,
      y(note),
    ]);

    expect(notes).toEqual([
      ['no votes', rows.silent],
      ['unranked', rows.loose],
    ]);
  });
});

describe('ForestPlot', () => {
  beforeEach(() => {
    stubPlotFrame();
  });

  afterEach(cleanup);

  test('renders nothing when labels is empty', () => {
    const { container } = render(<ForestPlot rows={[]} labels={[]} domain={NET_DOMAIN} />);

    expect(container.firstChild).toBeNull();
  });
});

describe('CategoryForests', () => {
  beforeEach(() => {
    stubPlotFrame();
  });

  afterEach(cleanup);

  test('draws every category on the same axis, labelled by display name', async () => {
    const board = (category: Category, standings: CategoryStanding[]): CategoryBoard => ({
      category,
      votes: 40,
      effective_votes: 40,
      standings,
      unranked: [],
    });
    const categories = [
      board('docs', [refit('a', 40), refit('b', 0)]),
      board('message', [refit('a', 10), refit('b', -25)]),
    ];

    const { container } = render(
      <CategoryForests categories={categories} systems={['a', 'b']} names={{ a: 'A', b: 'B' }} />,
    );
    await vi.waitFor(() => {
      expect(container.querySelectorAll('svg')).toHaveLength(2);
    });

    const captions = [...container.querySelectorAll('figcaption')].map((node) => node.textContent);

    expect(captions).toEqual(['Docs, 40 votes', 'Message, 40 votes']);

    const ticks = (axis: 'x' | 'y') =>
      [...container.querySelectorAll('svg')].map((svg) =>
        [...svg.querySelectorAll(`g[aria-label="${axis}-axis tick label"] text`)].map(
          (node) => node.textContent,
        ),
      );
    const axes = ticks('x');

    expect(axes[0]).not.toEqual([]);
    expect(axes[1]).toEqual(axes[0]);
    expect(ticks('y')).toEqual([
      ['A', 'B'],
      ['A', 'B'],
    ]);
  });
});
