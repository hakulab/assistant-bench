import * as Plot from '@observablehq/plot';
import { useCallback } from 'react';

import { grid, HALO, LABEL_GAP, labelMargin, tip } from '@/components/charts/chart-marks';
import { PlotFigure, type PlotFrame } from '@/components/charts/PlotFigure';
import { forestTicks, labelledTicks, unplacedText } from '@/lib/forest';
import { formatCountOf, formatScore } from '@/lib/format';
import type { CategoryStanding } from '@/lib/report';

interface ForestDatum {
  y: string;
  score: number;
  refit: CategoryStanding;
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
  /** Names the chart, unless an enclosing figure's caption already does. */
  label?: string;
}

const SERIES = 'var(--chart-series)';
const SURFACE = 'var(--background)';
const ROW_HEIGHT = 30;
/** Room between the plot's left edge and the axis start, where a dot at the start overhangs. */
const DOT_INSET = 8;

/** Hollow points mark preliminary coverage. */
function forestMarks(data: ForestDatum[]): Plot.Markish {
  return Plot.dot(data, {
    x: 'score',
    y: 'y',
    r: 6,
    fill: SURFACE,
    stroke: SERIES,
    strokeWidth: 2,
  });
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
  { rows, labels, unranked = [], domain }: ForestPlotProps,
  { width, measure }: PlotFrame,
): Plot.PlotOptions {
  const data = rows.map(({ label, refit }): ForestDatum => ({
    y: label,
    score: refit.score,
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
  const labelled = new Set(labelledTicks(domain, width - marginLeft - DOT_INSET));

  return {
    marginLeft,
    marginRight: 16,
    marginBottom: 28,
    x: {
      domain,
      ticks,
      tickFormat: (tick: number) => (labelled.has(tick) ? formatScore(tick) : ''),
      insetLeft: DOT_INSET,
      label: null,
    },
    y: { domain: labels, label: null, tickSize: 0, tickPadding: LABEL_GAP },
    color: { type: 'identity' },
    marks: [
      grid('x', ticks),
      forestMarks(data),
      unplacedLabels(empty, domain),
      tip(
        data,
        Plot.pointerY({
          x: 'score',
          y: 'y',
          title: ({ y, refit }: ForestDatum) =>
            `${y}\n${formatScore(refit.score)}\n${formatCountOf(refit.votes, 'vote')}`,
        }),
      ),
    ],
  };
}

/** One forest plot of category refits, labelled by system or by category. */
export function ForestPlot({ rows, labels, unranked, domain, label }: ForestPlotProps) {
  const plot = useCallback(
    (frame: PlotFrame) => forestPlotOptions({ rows, labels, unranked, domain }, frame),
    [rows, labels, unranked, domain],
  );

  if (labels.length === 0) {
    return null;
  }

  return <PlotFigure plot={plot} height={forestPlotHeight(labels)} label={label} />;
}
