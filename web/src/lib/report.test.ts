import { z } from 'astro/zod';
import { describe, expect, test } from 'vitest';

import { displayVoteScores } from '@/lib/ranking';
import { reportSchema } from '@/lib/report';
import { readFixture, readReport } from '@/test/fixture';
import { schemaShape } from '@/test/json-schema';

function replaceField(payload: object, path: (string | number)[], value: unknown): void {
  let parent = payload;
  for (const key of path.slice(0, -1)) {
    const child: unknown = Reflect.get(parent, key);
    if (typeof child !== 'object' || child === null) {
      throw new Error(`No object at ${path.join('.')}`);
    }
    parent = child;
  }
  Reflect.set(parent, path[path.length - 1], value);
}

describe('reportSchema', () => {
  test.each([
    ['unknown category system', ['categories', 0, 'standings', 0, 'system'], 'unlisted-system'],
    ['repeated category', ['categories', 1, 'category'], 'docs'],
    ['cost gap beside a mean cost', ['standings', 0, 'cost_gap'], 'unreported'],
  ] satisfies [string, (string | number)[], unknown][])(
    'rejects a checker %s',
    async (_name, path, value) => {
      const payload = await readFixture('report-checkers');
      replaceField(payload, ['results', ...path], value);

      expect(reportSchema.safeParse(payload).success).toBe(false);
    },
  );

  test.each(['unknown', 'punctuation'])(
    'rejects the %s issue code in an aggregate',
    async (defect) => {
      const payload = await readFixture();
      replaceField(payload, ['results', 'standings', 0, 'defects'], { [defect]: 1 });

      expect(reportSchema.safeParse(payload).success).toBe(false);
    },
  );

  test('roundtrips every writing issue count in the published order', async () => {
    const payload = await readFixture();
    const parsed = reportSchema.parse(JSON.parse(JSON.stringify(payload)));
    if (parsed.results.scorer !== 'votes') {
      throw new Error('Expected votes fixture');
    }
    const row = parsed.results.standings.find((standing) => standing.system === 'acme-mini');

    expect(row?.defects).toEqual({
      scope: 2,
      facts: 2,
      clarity: 2,
      tone: 2,
      mechanics: 0,
      formulaic: 2,
      length: 1,
    });
    expect(Object.keys(row?.defects ?? {})).toEqual([
      'scope',
      'facts',
      'clarity',
      'tone',
      'mechanics',
      'formulaic',
      'length',
    ]);
    expect(reportSchema.parse(parsed)).toEqual(parsed);
  });

  test.each([
    ['family', '../outside'],
    ['family', '/outside'],
    ['family', 'family\n'],
    ['round', '../outside'],
    ['round', '2026-10-21\n'],
    ['round', '２０２６-１０-２１'],
  ])('rejects unsafe frozen %s %j', async (field, value) => {
    const payload = await readFixture();

    expect(reportSchema.safeParse({ ...payload, [field]: value }).success).toBe(false);
  });

  test.each(['report', 'report-early', 'report-checkers'] as const)(
    'parses the %s votes round the pydantic models write',
    async (name) => {
      const payload = await readFixture(name);

      const parsed = reportSchema.parse(payload);

      expect(parsed).toEqual(payload);
    },
  );

  test('rejects a negative category effective vote total', async () => {
    const payload = await readFixture();
    replaceField(payload, ['results', 'categories', 0, 'effective_votes'], -1);

    expect(reportSchema.safeParse(payload).success).toBe(false);
  });

  test.each([
    ['unknown method kind', ['method', 'kind'], 'bradley-terry'],
    ['nonpositive L2 penalty', ['method', 'l2_penalty'], 0],
    ['a score above 1', ['standings', 0, 'score'], 1.1],
    ['a category score below -1', ['categories', 0, 'standings', 0, 'score'], -1.1],
  ] satisfies [string, (string | number)[], unknown][])(
    'rejects votes rounds with %s',
    async (_, path, value) => {
      const payload = await readFixture();
      replaceField(payload, ['results', ...path], value);

      expect(reportSchema.safeParse(payload).success).toBe(false);
    },
  );

  test('rejects votes rounds with duplicate category boards', async () => {
    const payload = await readFixture();
    const results = payload.results as { categories: unknown[] };
    results.categories.push(results.categories[0]);

    expect(reportSchema.safeParse(payload).success).toBe(false);
  });

  test('parses the tests round the pydantic models write', async () => {
    const payload = await readFixture('report-tests');

    const parsed = reportSchema.parse(payload);

    expect(parsed).toEqual(payload);
  });

  test.each([
    ['no standings', ['standings'], []],
    ['an interval above one', ['standings', 0, 'pass_rate', 'upper'], 1.5],
    ['pass^k with one sample', ['samples'], 1],
    ['pass^k missing with several samples', ['standings', 0, 'pass_hat_k'], null],
    ['a leader outside the standings', ['decision', 'leader'], 'acme-new'],
    ['a leader tied with itself', ['decision', 'tied'], ['acme-pro']],
    ['a repeated tie', ['decision', 'tied'], ['acme-mini', 'acme-mini']],
    ['an unknown category system', ['categories', 0, 'standings', 0, 'system'], 'acme-new'],
    ['a repeated category', ['categories', 1, 'category'], 'bug-fix'],
    ['a cost gap beside a mean cost', ['standings', 0, 'cost_gap'], 'unreported'],
    ['an unknown mean cost without a gap', ['standings', 0, 'mean_cost_usd'], null],
  ] satisfies [string, (string | number)[], unknown][])(
    'rejects tests results with %s',
    async (_, path, value) => {
      const payload = await readFixture('report-tests');
      replaceField(payload, ['results', ...path], value);

      expect(reportSchema.safeParse(payload).success).toBe(false);
    },
  );

  test.each([
    ['standing fingerprint', ['standings', 0, 'fingerprint'], 'duplicate'],
    ['preliminary flag', ['standings', 0, 'preliminary'], true],
    ['category preliminary flag', ['categories', 0, 'standings', 0, 'preliminary'], true],
    ['unknown reference', ['reference'], 'unknown'],
    ['duplicate membership', ['unranked'], ['acme-large']],
    ['category duplicate membership', ['categories', 0, 'unranked'], ['acme-large']],
    ['unknown opponent', ['head_to_head', 0, 'opponent'], 'unknown'],
    ['unknown category', ['categories', 0, 'category'], 'unknown'],
    ['unknown unranked system', ['unranked'], ['unknown']],
    ['unknown category system', ['categories', 0, 'unranked'], ['unknown']],
    ['empty system id', ['standings', 0, 'system'], ''],
    ['cost gap beside a mean cost', ['standings', 0, 'cost_gap'], 'unpriced'],
  ] satisfies [string, (string | number)[], unknown][])(
    'rejects inconsistent %s',
    async (_, path, value) => {
      const payload = await readFixture();
      replaceField(payload, ['results', ...path], value);

      const result = reportSchema.safeParse(payload);

      expect(result.success).toBe(false);
    },
  );

  test.each(['missing', 'extra', 'blank label', 'duplicate label', 'extra field'])(
    'rejects %s public metadata',
    async (change) => {
      const payload = reportSchema.parse(await readFixture());
      const [first, second] = Object.keys(payload.systems);
      switch (change) {
        case 'missing':
          Reflect.deleteProperty(payload.systems, first);
          break;
        case 'extra':
          payload.systems.unused = { display_name: 'Unused', fingerprint: null };
          break;
        case 'blank label':
          payload.systems[first].display_name = '  ';
          break;
        case 'duplicate label':
          payload.systems[first].display_name = payload.systems[second].display_name;
          break;
        case 'extra field':
          Reflect.set(payload.systems[first], 'route', 'private-route');
          break;
      }

      expect(reportSchema.safeParse(payload).success).toBe(false);
    },
  );

  test('preserves recorded method parameters', async () => {
    const payload = await readReport('report', 'votes');
    payload.results.method.l2_penalty = 0.25;

    const parsed = reportSchema.parse(payload);

    expect(parsed).toEqual(payload);
  });

  test('admits what the JSON Schema of the pydantic models admits', async () => {
    const committed = await readFixture('report.schema');

    const shape = schemaShape(z.toJSONSchema(reportSchema, { io: 'output' }));

    expect(shape).toEqual(schemaShape(committed));
  });

  test('displays expected net scores per 100 comparisons', async () => {
    const payload = await readReport('report', 'votes');
    const { results } = payload;

    expect(reportSchema.parse(payload)).toEqual(payload);
    expect(displayVoteScores(results).standings[0]?.score).toBeCloseTo(
      results.standings[0].score * 100,
    );
  });

  test('rejects a field the pydantic models do not write', async () => {
    const report = await readFixture();
    const results = report.results as { standings: Record<string, unknown>[] };
    results.standings[0].model = 'acme/large';

    const result = reportSchema.safeParse(report);

    expect(result.error?.issues.map((issue) => issue.code)).toEqual(['unrecognized_keys']);
  });
});
