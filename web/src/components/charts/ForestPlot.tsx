import * as Plot from '@observablehq/plot';
import { useCallback } from 'react';

import {
  grid,
  HALO,
  LABEL_GAP,
  labelMargin,
  referenceRule,
  tip,
} from '@/components/charts/chart-marks';
import { PlotFigure, type PlotFrame } from '@/components/charts/PlotFigure';
import {
  ARROWHEAD,
  clip,
  forestTicks,
  labelledTicks,
  onAxis,
  unplacedText,
  type Clipped,
} from '@/lib/forest';
import { formatCountOf, formatScore } from '@/lib/format';
import type { CategoryStanding } from '@/lib/report';

interface ForestDatum {
  y: string | number;
  score: number;
  clipped: Clipped;
  preliminary: boolean;
}

export interface ForestPlotRow {
  label: string;
  refit: CategoryStanding;
}

interface ForestPlotProps {
  rows: ForestPlotRow[];
  /** Every row label from top to bottom, including labels without a row. */
  labels: string[];
  /** The labels without a row whose systems are unranked. Other such labels lack votes. */
  unranked?: string[];
  /** Shared across category plots so their points use the same scale. */
  domain: [number, number];
  anchorScore?: number;
  /** Names the chart, unless an enclosing figure's caption already does. */
  label?: string;
}

const SERIES = 'var(--chart-series)';
const SURFACE = 'var(--background)';
const ROW_HEIGHT = 30;
/** Room between the plot's left edge and the axis start, where a dot at the start overhangs. */
const ARROW_INSET = 8;

/** `ARROWHEAD` as a d3 symbol, with its tip at the dot's position. */
const arrowhead = {
  draw(context: Pick<CanvasPath, 'moveTo' | 'lineTo' | 'closePath'>) {
    const { width, height } = ARROWHEAD;
    context.moveTo(0, 0);
    context.lineTo(width, -height / 2);
    context.lineTo(width, height / 2);
    context.closePath();
  },
};

/** Hollow points mark preliminary coverage. A clipped point keeps an arrowhead. */
function forestMarks(data: ForestDatum[], [start]: [number, number]): Plot.Markish[] {
  return [
    Plot.dot(
      data.filter((datum) => datum.clipped.offScale),
      { x: start, y: 'y', symbol: arrowhead, fill: SERIES },
    ),
    Plot.dot(
      data.filter((datum) => !datum.clipped.offScale),
      {
        x: (datum: ForestDatum) => datum.clipped.score,
        y: 'y',
        r: 6,
        fill: (datum: ForestDatum) => (datum.preliminary ? SURFACE : SERIES),
        stroke: (datum: ForestDatum) => (datum.preliminary ? SERIES : SURFACE),
        strokeWidth: 2,
      },
    ),
  ];
}

/** Keeps a clipped point's actual value visible on plots without a score column. */
function offScaleLabels(data: ForestDatum[]): Plot.Markish {
  return Plot.text(
    data.filter((datum) => datum.clipped.offScale),
    {
      x: (datum: ForestDatum) => datum.clipped.score,
      y: 'y',
      text: (datum: ForestDatum) => formatScore(datum.score),
      dx: ARROWHEAD.width + 4,
      textAnchor: 'start',
      fill: 'var(--muted-foreground)',
      ...HALO,
    },
  );
}

/** Says at the axis start why a row has no point. */
function unplacedLabels(
  rows: { y: string; text: string }[],
  [start]: [number, number],
): Plot.Markish {
  return Plot.text(rows, {
    x: start,
    y: 'y',
    text: 'text',
    textAnchor: 'start',
    fill: 'var(--faint)',
    ...HALO,
  });
}

/** Height in CSS pixels. */
export const forestPlotHeight = (labels: string[]) => labels.length * ROW_HEIGHT + 36;

export function forestPlotOptions(
  { rows, labels, unranked = [], domain, anchorScore }: ForestPlotProps,
  { width, measure }: PlotFrame,
): Plot.PlotOptions {
  const data = rows.map(({ label, refit }): ForestDatum & { refit: CategoryStanding } => ({
    y: label,
    score: refit.score,
    clipped: clip(refit, domain),
    preliminary: true,
    refit,
  }));

  const placed = new Set(rows.map((row) => row.label));
  const empty = labels
    .filter((label) => !placed.has(label))
    .map((label) => ({
      y: label,
      text: unplacedText[unranked.includes(label) ? 'unranked' : 'no-votes'],
    }));

  const marginLeft = labelMargin(labels, measure);
  const ticks = forestTicks(domain);
  const labelled = new Set(labelledTicks(domain, width - marginLeft - ARROW_INSET, anchorScore));

  return {
    marginLeft,
    marginRight: 16,
    marginBottom: 28,
    x: {
      domain,
      ticks,
      tickFormat: (tick: number) => (labelled.has(tick) ? formatScore(tick) : ''),
      insetLeft: ARROW_INSET,
      label: null,
    },
    y: { domain: labels, label: null, tickSize: 0, tickPadding: LABEL_GAP },
    color: { type: 'identity' },
    marks: [
      grid('x', ticks),
      onAxis(domain, anchorScore) ? referenceRule(anchorScore) : null,
      forestMarks(data, domain),
      offScaleLabels(data),
      unplacedLabels(empty, domain),
      tip(
        data,
        Plot.pointerY({
          x: (datum: (typeof data)[number]) => datum.clipped.score,
          y: 'y',
          title: ({ y, refit }: (typeof data)[number]) =>
            `${String(y)}\n${formatScore(refit.score)}\n${formatCountOf(refit.votes, 'vote')}`,
        }),
      ),
    ],
  };
}

/**
 * One forest plot of category refits, labelled by system or by category. A refit has no interval,
 * so every point is drawn preliminary.
 */
export function ForestPlot({
  rows,
  labels,
  unranked,
  domain,
  anchorScore,
  label,
}: ForestPlotProps) {
  const plot = useCallback(
    (frame: PlotFrame) => forestPlotOptions({ rows, labels, unranked, domain, anchorScore }, frame),
    [rows, labels, unranked, domain, anchorScore],
  );

  if (labels.length === 0) {
    return null;
  }

  return <PlotFigure plot={plot} height={forestPlotHeight(labels)} label={label} />;
}
