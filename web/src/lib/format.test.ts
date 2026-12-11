import { describe, expect, test } from 'vitest';

import { formatPercent, formatPercentRange, formatScore, MISSING } from '@/lib/format';

describe('formatScore', () => {
  test.each([
    [-161.4, '\u2212161'],
    [1628.2, '1,628'],
  ])('prints %d as a whole score with a minus sign', (score, text) => {
    expect(formatScore(score)).toBe(text);
  });
});

describe('formatPercent', () => {
  test.each([
    [-0.124, '−12%'],
    [-0, '0%'],
    [-0.004, '0%'],
    [0, '0%'],
    [0.566, '57%'],
    [null, MISSING],
  ])('prints %s with a typographic minus sign when negative', (value, text) => {
    expect(formatPercent(value)).toBe(text);
  });
});

describe('formatPercentRange', () => {
  test.each([
    [{ lower: 0.0301, upper: 0.5635 }, '3–56%'],
    [{ lower: 0.995, upper: 1 }, '100–100%'],
    [{ lower: 0, upper: 0.39 }, '0–39%'],
    [{ lower: -0, upper: 0.05 }, '0–5%'],
    [{ lower: -0.004, upper: 0.05 }, '0–5%'],
    [{ lower: 0.285, upper: 0.5 }, '29–50%'],
    [{ lower: -0.15, upper: -0.02 }, '−15–−2%'],
    [{ lower: -0.08, upper: 0.12 }, '−8–12%'],
  ])('rounds %j to whole percents on both ends', (interval, text) => {
    expect(formatPercentRange(interval)).toBe(text);
  });
});
