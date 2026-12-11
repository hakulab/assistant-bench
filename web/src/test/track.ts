/** How a table row's `ScoreTrack` draws its system, read from the classes that style each mark. */
export interface TrackDrawing {
  dot: 'filled' | 'hollow' | 'none';
  /** The dot's and each gridline's positions on the axis, as `left` styles. */
  dotAt: string | null;
  gridAt: string[];
}

export function trackDrawing(row: Element): TrackDrawing {
  const track = row.querySelector('[data-slot="score-track"]');
  if (track === null) {
    throw new Error(`the row "${row.textContent}" draws no score track`);
  }

  const dot = track.querySelector<HTMLElement>('.rounded-full');

  return {
    dot:
      dot === null
        ? 'none'
        : dot.classList.contains('bg-background') && dot.classList.contains('border-chart-series')
          ? 'hollow'
          : dot.classList.contains('bg-chart-series')
            ? 'filled'
            : 'none',
    dotAt: dot?.style.left ?? null,
    gridAt: [...track.querySelectorAll<HTMLElement>('.bg-chart-grid')].map(
      (line) => line.style.left,
    ),
  };
}
