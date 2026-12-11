"""Capture, export, and confirm delayed public arena standings."""

import argparse
import json
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NoReturn, override

from pydantic import Json, TypeAdapter, ValidationError
from sqlalchemy import and_, delete, exists, func, literal, or_, select, tuple_, update
from sqlalchemy.dialects import sqlite
from sqlalchemy.orm import aliased

from assistant_bench import report, schema
from assistant_bench.arena import d1, settlement
from assistant_bench.arena.publication import ArenaModel, canonical_digest, timestamp_ms
from assistant_bench.database import D1Error, Database, execute, fetch_all
from assistant_bench.families import (
    Family,
    FamilyName,
    VotesSettings,
    family_names,
    load_family,
)
from assistant_bench.harnesses.identity import FingerprintMismatchError
from assistant_bench.messages import InputError
from assistant_bench.paths import REPORTS_DIR, write_atomically


EMBARGO = timedelta(hours=2)

type Manifest = dict[FamilyName, int]
type Standings = dict[FamilyName, report.Report | None]

_MANIFEST = TypeAdapter(Manifest)
_STANDINGS = TypeAdapter(Standings)


class _Candidate(ArenaModel):
    family: FamilyName
    hour_slot: int
    report: Json[report.Report] | None
    published_at: int | None


def _hour(time: datetime) -> datetime:
    return time.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def _public_families() -> list[Family]:
    return [
        family
        for name in family_names()
        if (family := load_family(name)).settings.public
        and isinstance(family.settings, VotesSettings)
    ]


# ── Capture ──


def capture(
    private: Database,
    production: Database,
    families: Sequence[Family],
    started_at: datetime,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    on_step: Callable[[str, str], None] = lambda _family, _step: None,
) -> None:
    for family in families:
        on_step(family.name, 'capturing snapshot')
        snapshot = settlement.capture(
            family, private, production, started_at, revision=None
        )
        closed = None
        cutoffs = None
        if snapshot is not None:
            on_step(family.name, 'reading evidence')
            evidence = settlement.analysis(private, snapshot)
            cutoffs = evidence.cutoffs
            if evidence.ordinary or evidence.settlements:
                on_step(family.name, 'scoring standings')
                public_snapshot = snapshot.model_copy(
                    update={'closed_at': _hour(started_at)}
                )
                closed = settlement.score(public_snapshot, evidence)
        on_step(family.name, 'staging candidate')
        stage(
            private,
            family.name,
            closed,
            started_at,
            max(now(), started_at),
            cutoffs=cutoffs,
            has_archive=closed is None
            and any((REPORTS_DIR / family.name).glob('*.json')),
        )


def stage(
    database: Database,
    family: str,
    closed: report.Report | None,
    started_at: datetime,
    captured_at: datetime,
    *,
    cutoffs: report.Cutoffs | None = None,
    has_archive: bool = False,
) -> None:
    payload = None if closed is None else closed.model_dump_json()
    facts = (
        None
        if closed is None
        else closed.model_dump(mode='json', exclude={'round', 'closed_at'})
    )
    digest = canonical_digest(facts, ensure_ascii=True)

    candidates = schema.LeaderboardCandidates
    hour_slot = timestamp_ms(_hour(started_at))
    captured = timestamp_ms(captured_at)
    cutoffs_json = None if cutoffs is None else cutoffs.model_dump_json()

    prior = (
        select(candidates.hour_slot, candidates.digest)
        .where(candidates.family == family)
        .order_by(candidates.hour_slot.desc())
        .limit(1)
        .cte('prior')
    )
    advanced = exists(
        select(literal(1))
        .select_from(prior)
        .where(prior.c.hour_slot < hour_slot, prior.c.digest != digest)
    )
    condition = (
        or_(~exists(select(literal(1)).select_from(prior)), advanced)
        if payload is not None or has_archive
        else advanced
    )
    source = select(
        literal(family),
        literal(hour_slot),
        literal(captured),
        literal(digest),
        literal(payload),
        literal(cutoffs_json),
    ).where(condition)
    execute(
        database,
        sqlite.insert(candidates).from_select(
            [
                candidates.family,
                candidates.hour_slot,
                candidates.captured_at,
                candidates.digest,
                candidates.report_json,
                candidates.cutoffs_json,
            ],
            source,
        ),
    )


# ── Release ──


def export(
    database: Database,
    families: Sequence[str],
    output: Path,
    manifest_path: Path,
    now: datetime,
) -> bool:
    """Write the build overlay and its private deployment manifest.

    Return whether the overlay contains an unconfirmed, matured candidate.
    """
    deadline = timestamp_ms(now - EMBARGO)
    candidates = schema.LeaderboardCandidates
    family_values = func.json_each(json.dumps(list(families))).table_valued('value')
    ready = (
        select(candidates.family, func.max(candidates.hour_slot).label('hour_slot'))
        .where(
            or_(
                candidates.published_at.is_not(None), candidates.captured_at <= deadline
            ),
            candidates.family.in_(select(family_values.c.value)),
        )
        .group_by(candidates.family)
        .cte('ready')
    )
    stmt = (
        select(
            candidates.family,
            candidates.hour_slot,
            candidates.report_json.label('report'),
            candidates.published_at,
        )
        .join(
            ready,
            and_(
                candidates.family == ready.c.family,
                candidates.hour_slot == ready.c.hour_slot,
            ),
        )
        .order_by(candidates.family)
    )
    standings: Standings = {}
    manifest: Manifest = {}
    for candidate in fetch_all(database, stmt, _Candidate):
        if candidate.report is not None and candidate.report.family != candidate.family:
            raise ValueError('The candidate report names another family.')
        standings[candidate.family] = candidate.report
        if candidate.published_at is None:
            manifest[candidate.family] = candidate.hour_slot

    write_atomically(output, _STANDINGS.dump_json(standings).decode() + '\n')
    write_atomically(manifest_path, _MANIFEST.dump_json(manifest).decode() + '\n')
    return bool(manifest)


def mark(database: Database, manifest: Mapping[str, int], now: datetime) -> None:
    if not manifest:
        return

    candidates = schema.LeaderboardCandidates
    entries = func.json_each(json.dumps(dict(manifest))).table_valued('key', 'value')
    newer = aliased(candidates, name='newer')
    execute(
        database,
        update(candidates)
        .values(published_at=timestamp_ms(now))
        .where(
            tuple_(candidates.family, candidates.hour_slot).in_(
                select(entries.c.key, entries.c.value)
            ),
            candidates.captured_at <= timestamp_ms(now - EMBARGO),
            candidates.published_at.is_(None),
            ~exists(
                select(literal(1)).where(
                    newer.family == candidates.family,
                    newer.published_at.is_not(None),
                    newer.hour_slot > candidates.hour_slot,
                )
            ),
        ),
    )

    deployed = aliased(candidates, name='deployed')
    execute(
        database,
        delete(candidates).where(
            exists(
                select(literal(1)).where(
                    deployed.family == candidates.family,
                    deployed.published_at.is_not(None),
                    deployed.hour_slot > candidates.hour_slot,
                    or_(
                        candidates.published_at.is_(None),
                        func.date(deployed.hour_slot // 1000, 'unixepoch')
                        == func.date(candidates.hour_slot // 1000, 'unixepoch'),
                    ),
                )
            )
        ),
    )


# ── Command ──


class _Parser(argparse.ArgumentParser):
    @override
    def error(self, message: str, *, command: str | None = None) -> NoReturn:
        invocation = self.prog if command is None else f'{self.prog} {command}'
        self.exit(
            2, f'Arena `{invocation}` failed during argument parsing (input error).\n'
        )


def main() -> None:
    """Run one protected publication step with a public-log-safe failure message."""
    parser = _Parser(prog='leaderboard', description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('capture')
    export_parser = commands.add_parser('export')
    export_parser.add_argument('output', type=Path)
    export_parser.add_argument('manifest', type=Path)
    commands.add_parser('mark').add_argument('manifest', type=Path)
    args, extra = parser.parse_known_args()
    if extra:
        parser.error('Unexpected arguments.', command=args.command)

    family_name: str | None = None
    step = 'opening private database'

    def on_step(name: str, phase: str) -> None:
        nonlocal family_name, step
        family_name, step = name, phase

    try:
        with d1.connect('private') as database:
            match args.command:
                case 'capture':
                    step = 'loading public families'
                    families = _public_families()
                    step = 'opening production database'
                    with d1.connect('production') as production:
                        capture(
                            database,
                            production,
                            families,
                            datetime.now(UTC),
                            on_step=on_step,
                        )
                        family_name = None
                        step = 'closing production database'
                case 'export':
                    step = 'loading public families'
                    names = [family.name for family in _public_families()]
                    step = 'exporting standings'
                    changed = export(
                        database, names, args.output, args.manifest, datetime.now(UTC)
                    )
                    print('true' if changed else 'false')
                case 'mark':
                    step = 'reading manifest'
                    manifest = _MANIFEST.validate_json(args.manifest.read_bytes())
                    step = 'confirming deployment'
                    mark(database, manifest, datetime.now(UTC))
                case _:
                    parser.error('Unknown leaderboard command.')
            step = 'closing private database'
    except Exception as error:
        family = f' for `{family_name}`' if family_name is not None else ''
        category = _failure_category(error, step)
        raise SystemExit(
            f'Arena leaderboard `{args.command}` failed while {step}{family} '
            f'({category}).'
        ) from None


def _failure_category(error: Exception, step: str) -> str:
    if isinstance(error, report.PublishedFingerprintError):
        return 'published fingerprint mismatch'
    if isinstance(error, FingerprintMismatchError):
        return 'fingerprint mismatch'
    if isinstance(error, (D1Error, sqlite3.Error)):
        return 'database error'
    if isinstance(error, ValidationError) and step == 'capturing snapshot':
        return 'snapshot validation failed'
    if isinstance(error, (InputError, ValidationError)) or (
        isinstance(error, OSError) and step == 'reading manifest'
    ):
        return 'input error'
    return 'unexpected error'


if __name__ == '__main__':
    main()
