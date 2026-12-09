import { hex, signer } from './hmac';

export type SystemPair = readonly [string, string];

export interface Comparison {
  caseKey: string;
  systems: SystemPair;
}

export interface CandidateGroup {
  systems: SystemPair;
  caseKeys: readonly string[];
}

export interface PairCases {
  low_system: string;
  high_system: string;
  case_keys: string;
}

export interface VotedComparison {
  case_key: string;
  a_system: string;
  b_system: string;
}

/** Ranks items in one voter's fixed private order, as hex digests that compare as strings. */
export type Rank = (...parts: string[]) => Promise<string>;

export const key = (...parts: string[]) => JSON.stringify(parts);
export const sorted = (a: string, b: string): SystemPair => (a < b ? [a, b] : [b, a]);

export function ranker(actorKey: string, actor: string, family: string): Rank {
  const sign = signer(actorKey);
  return async (...parts) => hex(await sign(key('draw', actor, family, ...parts)));
}

export function candidates(
  facts: readonly PairCases[],
  voted: readonly VotedComparison[],
): Map<string, CandidateGroup> {
  const history = Map.groupBy(voted, ({ a_system: a, b_system: b }) => key(...sorted(a, b)));
  const groups = new Map<string, CandidateGroup>();

  for (const { low_system: low, high_system: high, case_keys } of facts) {
    const systems = sorted(low, high);
    const pairKey = key(...systems);
    const caseKeys = JSON.parse(case_keys) as string[];
    const votes = history.get(pairKey);
    const done = votes && new Set(votes.map(({ case_key }) => case_key));
    const remaining = done ? caseKeys.filter((caseKey) => !done.has(caseKey)) : caseKeys;

    if (remaining.length > 0) {
      groups.set(pairKey, { systems, caseKeys: remaining });
    }
  }

  return groups;
}

export async function ordered<T>(items: readonly T[], rank: (item: T) => Promise<string>) {
  const ranks = await Promise.all(items.map(rank));
  return items
    .map((item, index) => ({ item, rank: ranks[index] }))
    .sort((a, b) => (a.rank < b.rank ? -1 : a.rank > b.rank ? 1 : 0));
}

async function caseOrder(rank: Rank, { systems, caseKeys }: CandidateGroup) {
  const order = await ordered(caseKeys, (caseKey) => rank('case', ...systems, caseKey));
  return order.map(({ item }) => item);
}

/** Requires non-empty `groups`. */
export async function draw(
  rank: Rank,
  groups: ReadonlyMap<string, CandidateGroup>,
  coverage: ReadonlyMap<string, number>,
): Promise<Comparison> {
  const pairs = [...groups].map(([pairKey, group]) => ({
    group,
    votes: coverage.get(pairKey) ?? 0,
  }));
  const fewest = Math.min(...pairs.map(({ votes }) => votes));
  const [chosen] = await ordered(
    pairs.filter(({ votes }) => votes === fewest),
    ({ group }) => rank('pair', ...group.systems),
  );
  const { group } = chosen.item;
  const [caseKey] = await caseOrder(rank, group);
  return { caseKey, systems: group.systems };
}

export async function next(
  rank: Rank,
  group: CandidateGroup | undefined,
  current: string,
): Promise<Comparison | null> {
  if (group === undefined) {
    return null;
  }

  const order = await caseOrder(rank, group);
  const caseKey = order[(order.indexOf(current) + 1) % order.length];
  return caseKey === current ? null : { caseKey, systems: group.systems };
}

export function reserve(groups: Map<string, CandidateGroup>, { caseKey, systems }: Comparison) {
  const pairKey = key(...systems);
  const group = groups.get(pairKey);
  if (group === undefined) {
    return;
  }

  const caseKeys = group.caseKeys.filter((remaining) => remaining !== caseKey);
  if (caseKeys.length === 0) {
    groups.delete(pairKey);
  } else {
    groups.set(pairKey, { ...group, caseKeys });
  }
}
