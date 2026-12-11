import hashlib
import json
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

from assistant_bench.arena import d1, leaderboard, publication, settlement, votes
from assistant_bench.database import D1Error, SQLiteDatabase
from assistant_bench.harnesses import (
    FingerprintMismatchError,
    identity as harness_identity,
    pool_digest,
)
from assistant_bench.messages import InputError
from assistant_bench.report import PublishedFingerprintError, Report
from support import (
    ARENA_NAMES,
    ARENA_SYSTEMS,
    arena_database,
    arena_specs,
    fingerprinted_publication,
    make_case,
    make_spec,
    make_trial,
    make_votes_family,
    record_vote,
    stage_and_activate,
)


NOW = datetime(2026, 10, 21, 12, tzinfo=UTC)


@pytest.fixture
def closed_report() -> Report:
    path = Path(__file__).parents[1] / 'fixtures' / 'report.json'
    return Report.model_validate_json(path.read_bytes())


class TestCapture:
    @pytest.mark.parametrize(
        ('ignored_paths', 'matches_archive'),
        [(('options.effort',), True), ((), False)],
        ids=['ignored-spec-path', 'genuine-drift'],
    )
    def test_compares_captured_outputs_with_the_dated_report_before_staging(
        self,
        private_store: SQLiteDatabase,
        arena_store: SQLiteDatabase,
        reports_dir: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        ignored_paths: tuple[str, ...],
        matches_archive: bool,
    ) -> None:
        system = 'gpt-6-astra-high'
        family = make_votes_family('writing-en')
        recorded_spec = make_spec(
            system,
            options={
                'api': 'openai-chat-completions',
                'effort': 'high',
                'max_output_tokens': 4096,
                'prompt_digest': None,
            },
        )
        incoming_spec = make_spec(
            system,
            options={
                'api': 'openai-chat-completions',
                'effort': 'medium',
                'max_output_tokens': 4096,
                'prompt_digest': None,
            },
        )
        initial = fingerprinted_publication(system, recorded_spec, family=family.name)
        first_captured = datetime(2026, 11, 22, 12, tzinfo=UTC)
        stage_and_activate(arena_store, initial, first_captured - timedelta(days=1))
        record_vote(
            arena_store, initial, first_captured, actor='first', age=timedelta(hours=1)
        )
        initial_snapshot = settlement.capture(
            family, private_store, arena_store, first_captured, revision=None
        )
        assert initial_snapshot is not None
        dated = settlement.score(
            initial_snapshot, settlement.analysis(private_store, initial_snapshot)
        )
        archive = reports_dir / family.name / f'{dated.round}.json'
        archive.parent.mkdir(parents=True)
        archive.write_text(f'{dated.model_dump_json(indent=2)}\n')

        monkeypatch.setattr(harness_identity, 'IGNORED_SPEC_PATHS', ignored_paths)
        captured = datetime(2026, 12, 1, tzinfo=UTC)
        prepared = fingerprinted_publication(system, incoming_spec, family=family.name)
        with arena_database() as next_store:
            stage_and_activate(next_store, prepared, captured - timedelta(days=1))
            record_vote(
                next_store, prepared, captured, actor='reader', age=timedelta(hours=1)
            )
            if not matches_archive:
                with pytest.raises(
                    PublishedFingerprintError, match='changed its published fingerprint'
                ) as raised:
                    leaderboard.capture(private_store, next_store, [family], captured)
                assert 'options.effort' in str(raised.value)
                assert (
                    private_store.execute(
                        'SELECT family FROM leaderboard_candidates'
                    ).rows
                    == []
                )
                return

            leaderboard.capture(
                private_store, next_store, [family], captured, now=lambda: captured
            )
        output, manifest = tmp_path / 'current.json', tmp_path / 'manifest.json'
        assert leaderboard.export(
            private_store,
            [family.name],
            output,
            manifest,
            captured + leaderboard.EMBARGO,
        )
        released = Report.model_validate(json.loads(output.read_bytes())[family.name])
        assert released.systems[system].fingerprint == pool_digest(incoming_spec)
        assert released.systems[system].spec == incoming_spec
        assert json.loads(manifest.read_bytes()) == {
            family.name: int(captured.timestamp() * 1000)
        }

    def test_scores_official_stores_without_sealing_or_exporting_evidence(
        self, private_store: SQLiteDatabase, arena_store: SQLiteDatabase, tmp_path: Path
    ) -> None:
        fixture = make_votes_family()
        family = fixture.model_copy(
            update={'settings': fixture.settings.model_copy(update={'public': True})}
        )
        prepared_at = NOW - timedelta(days=1)
        public_case, held_case = make_case('public'), make_case('held', 'held-out')
        cases = [public_case, held_case]
        trials = [
            make_trial(case.id, system) for case in cases for system in ARENA_SYSTEMS
        ]
        production = publication.prepare(
            family,
            cases,
            trials,
            ARENA_NAMES,
            target='production',
            system_specs=arena_specs(),
        )
        private = publication.prepare(
            family,
            cases,
            trials,
            ARENA_NAMES,
            target='private',
            system_specs=arena_specs(),
        )

        for database, published in (
            (arena_store, production),
            (private_store, private),
        ):
            stage_and_activate(database, published, prepared_at)
            record_vote(
                database,
                published,
                NOW,
                actor=f'{published.target}-identity',
                age=timedelta(hours=1),
            )

        with arena_database() as staging:
            stage_and_activate(staging, production, prepared_at)
            record_vote(
                staging, production, NOW, actor='staging-only', age=timedelta(hours=1)
            )
            leaderboard.capture(
                private_store, arena_store, [family], NOW + timedelta(minutes=4)
            )

        current, manifest = tmp_path / 'current.json', tmp_path / 'manifest.json'
        assert leaderboard.export(
            private_store,
            [family.name],
            current,
            manifest,
            datetime.now(UTC) + timedelta(hours=3),
        )
        data = json.loads(current.read_bytes())[family.name]
        closed = Report.model_validate(data)
        assert closed.closed_at == NOW
        result = closed.results
        assert result.scorer == 'votes'
        assert result.votes == result.effective_votes == 2
        assert result.voters == 2
        assert result.cutoffs is None
        assert private_store.execute('SELECT id FROM vote_snapshots').rows == []
        (row,) = private_store.execute(
            'SELECT cutoffs_json FROM leaderboard_candidates'
        ).rows
        assert isinstance(row['cutoffs_json'], str)
        assert json.loads(row['cutoffs_json']) == {
            'production': {'id': 1, 'votes': 1},
            'private': {'id': 1, 'votes': 1},
        }
        assert all(
            value not in current.read_text()
            for value in (
                production.id,
                private.id,
                'private-identity',
                'production-identity',
                'staging-only',
                held_case.instruction,
            )
        )

    @pytest.mark.parametrize(
        ('clock_offset', 'expected_offset'),
        [(-30, 0), (15, 15)],
        ids=['clock-behind-start-clamps-to-start', 'clock-ahead-uses-now'],
    )
    def test_clamps_captured_at_to_at_least_started_at(
        self,
        private_store: SQLiteDatabase,
        arena_store: SQLiteDatabase,
        clock_offset: int,
        expected_offset: int,
    ) -> None:
        fixture = make_votes_family()
        family = fixture.model_copy(
            update={'settings': fixture.settings.model_copy(update={'public': True})}
        )
        prepared_at = NOW - timedelta(days=1)
        cases = [make_case('public')]
        trials = [make_trial('public', system) for system in ARENA_SYSTEMS]
        production = publication.prepare(
            family,
            cases,
            trials,
            ARENA_NAMES,
            target='production',
            system_specs=arena_specs(),
        )
        stage_and_activate(arena_store, production, prepared_at)
        record_vote(arena_store, production, NOW, actor='voter', age=timedelta(hours=1))
        started_at = NOW + timedelta(minutes=4)
        clock = started_at + timedelta(seconds=clock_offset)

        leaderboard.capture(
            private_store, arena_store, [family], started_at, now=lambda: clock
        )

        (row,) = private_store.execute(
            'SELECT captured_at FROM leaderboard_candidates'
        ).rows
        expected = int(
            (started_at + timedelta(seconds=expected_offset)).timestamp() * 1000
        )
        assert row == {'captured_at': expected}


class TestStage:
    def test_keeps_first_capture_and_deduplicates_only_consecutive_payloads(
        self, private_store: SQLiteDatabase, closed_report: Report
    ) -> None:
        same = closed_report.model_copy(update={'closed_at': NOW + timedelta(hours=1)})
        changed = closed_report.model_copy(
            update={
                'results': closed_report.results.model_copy(update={'dropped_votes': 1})
            }
        )
        family = closed_report.family
        leaderboard.stage(private_store, family, None, NOW, NOW)
        stages = [
            (0, closed_report),
            (0, changed),
            (1, same),
            (2, changed),
            (3, closed_report),
            (2, None),
        ]
        for offset, value in stages:
            hour = NOW + timedelta(hours=offset)
            leaderboard.stage(private_store, family, value, hour, hour)

        rows = private_store.execute(
            'SELECT hour_slot, report_json FROM leaderboard_candidates '
            'ORDER BY hour_slot'
        ).rows
        assert rows == [
            {
                'hour_slot': int((NOW + timedelta(hours=offset)).timestamp() * 1000),
                'report_json': value.model_dump_json(),
            }
            for offset, value in [(0, closed_report), (2, changed), (3, closed_report)]
        ]

    def test_uses_ascii_escaped_digest_for_non_ascii_reports(
        self, private_store: SQLiteDatabase, closed_report: Report
    ) -> None:
        first = next(iter(closed_report.systems))
        non_ascii = closed_report.model_copy(
            update={
                'systems': {
                    **closed_report.systems,
                    first: closed_report.systems[first].model_copy(
                        update={'display_name': 'Café'}
                    ),
                }
            }
        )
        facts = non_ascii.model_dump(mode='json', exclude={'round', 'closed_at'})
        expected = hashlib.sha256(
            json.dumps(
                facts, sort_keys=True, separators=(',', ':'), ensure_ascii=True
            ).encode()
        ).hexdigest()
        unescaped = hashlib.sha256(
            json.dumps(
                facts, sort_keys=True, separators=(',', ':'), ensure_ascii=False
            ).encode()
        ).hexdigest()
        assert expected != unescaped

        leaderboard.stage(private_store, non_ascii.family, non_ascii, NOW, NOW)

        (row,) = private_store.execute('SELECT digest FROM leaderboard_candidates').rows
        assert row == {'digest': expected}


class TestExport:
    @pytest.mark.parametrize('empty', [False, True])
    def test_observes_capture_time_and_preserves_dated_reports(
        self,
        private_store: SQLiteDatabase,
        closed_report: Report,
        reports_dir: Path,
        tmp_path: Path,
        empty: bool,
    ) -> None:
        family = closed_report.family
        historic = reports_dir / family / f'{closed_report.round}.json'
        historic.parent.mkdir(parents=True)
        historic.write_text(closed_report.model_dump_json())
        capture_end = NOW + timedelta(minutes=17)
        cutoff = capture_end + timedelta(hours=2)
        candidate = None if empty else closed_report
        leaderboard.stage(
            private_store, family, candidate, NOW, capture_end, has_archive=True
        )
        current, manifest = tmp_path / 'current.json', tmp_path / 'manifest.json'

        assert not leaderboard.export(
            private_store,
            [family],
            current,
            manifest,
            cutoff - timedelta(milliseconds=1),
        )
        assert (
            json.loads(current.read_bytes()) == json.loads(manifest.read_bytes()) == {}
        )
        assert not leaderboard.export(
            private_store, ['other'], current, manifest, cutoff
        )

        assert leaderboard.export(private_store, [family], current, manifest, cutoff)
        expected = None if candidate is None else candidate.model_dump(mode='json')
        assert json.loads(current.read_bytes()) == {family: expected}
        assert historic.read_text() == closed_report.model_dump_json()


class TestMark:
    def test_retries_and_cannot_replace_a_newer_confirmation(
        self, private_store: SQLiteDatabase, closed_report: Report, tmp_path: Path
    ) -> None:
        family = closed_report.family
        current, manifest = tmp_path / 'current.json', tmp_path / 'manifest.json'
        changed = closed_report.model_copy(
            update={
                'results': closed_report.results.model_copy(update={'dropped_votes': 1})
            }
        )
        earlier_day = NOW - timedelta(days=1)
        leaderboard.stage(private_store, family, changed, earlier_day, earlier_day)
        assert leaderboard.export(
            private_store, [family], current, manifest, earlier_day + timedelta(hours=2)
        )
        dated = json.loads(manifest.read_bytes())
        leaderboard.mark(private_store, dated, earlier_day + timedelta(hours=2))

        middle, newer = NOW + timedelta(hours=1), NOW + timedelta(hours=2)
        leaderboard.stage(private_store, family, closed_report, NOW, NOW)
        leaderboard.stage(private_store, family, changed, middle, middle)
        leaderboard.stage(private_store, family, None, newer, newer)
        assert leaderboard.export(
            private_store, [family], current, manifest, NOW + timedelta(hours=2)
        )
        initial = json.loads(manifest.read_bytes())
        leaderboard.mark(private_store, initial, NOW + timedelta(hours=2))
        assert not leaderboard.export(
            private_store, [family], current, manifest, NOW + timedelta(hours=2)
        )
        assert json.loads(current.read_bytes()) == {
            family: closed_report.model_dump(mode='json')
        }
        assert leaderboard.export(
            private_store, [family], current, manifest, middle + timedelta(hours=2)
        )
        older = json.loads(manifest.read_bytes())

        assert leaderboard.export(
            private_store, [family], current, manifest, newer + timedelta(hours=2)
        )
        selected = json.loads(manifest.read_bytes())
        assert json.loads(current.read_bytes()) == {family: None}
        leaderboard.mark(private_store, selected, newer + timedelta(hours=1))
        assert leaderboard.export(
            private_store, [family], current, manifest, newer + timedelta(hours=2)
        )

        for receipt in (selected, older, selected):
            leaderboard.mark(private_store, receipt, newer + timedelta(hours=2))
        assert not leaderboard.export(
            private_store, [family], current, manifest, newer + timedelta(hours=2)
        )
        assert json.loads(current.read_bytes()) == {family: None}
        assert json.loads(manifest.read_bytes()) == {}
        assert private_store.execute(
            'SELECT hour_slot FROM leaderboard_candidates ORDER BY hour_slot'
        ).rows == [{'hour_slot': dated[family]}, {'hour_slot': selected[family]}]


class TestMain:
    def test_reports_mature_candidates_until_confirmed(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        private_store: SQLiteDatabase,
        closed_report: Report,
        tmp_path: Path,
    ) -> None:
        family = make_votes_family(closed_report.family)
        captured = datetime(2000, 1, 1, tzinfo=UTC)
        leaderboard.stage(private_store, family.name, closed_report, captured, captured)
        output, manifest = tmp_path / 'current.json', tmp_path / 'manifest.json'
        export_args = ['leaderboard', 'export', str(output), str(manifest)]

        def connect(_: d1.TargetName) -> nullcontext[SQLiteDatabase]:
            return nullcontext(private_store)

        monkeypatch.setattr(d1, 'connect', connect)
        monkeypatch.setattr(leaderboard, '_public_families', lambda: [family])

        monkeypatch.setattr('sys.argv', export_args)
        leaderboard.main()
        assert capsys.readouterr().out == 'true\n'

        monkeypatch.setattr('sys.argv', ['leaderboard', 'mark', str(manifest)])
        leaderboard.main()

        monkeypatch.setattr('sys.argv', export_args)
        leaderboard.main()

        assert capsys.readouterr().out == 'false\n'

    def test_keeps_database_errors_out_of_public_logs(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def unavailable(_: str) -> None:
            raise D1Error('Private SQL reply with details.')

        monkeypatch.setattr('sys.argv', ['leaderboard', 'capture'])
        monkeypatch.setattr(d1, 'connect', unavailable)

        with pytest.raises(SystemExit) as caught:
            leaderboard.main()

        assert caught.value.code == (
            'Arena leaderboard `capture` failed while opening private database '
            '(database error).'
        )
        assert caught.value.__suppress_context__
        assert capsys.readouterr() == ('', '')

    def test_keeps_private_snapshot_errors_out_of_public_logs(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        private_store: SQLiteDatabase,
    ) -> None:
        def invalid_snapshot(*_args: object, **_kwargs: object) -> votes.Snapshot:
            return votes.Snapshot.model_validate(
                {'d1_reply': {'credential': 'fake-secret', 'votes': 173}}
            )

        def connect(_: d1.TargetName) -> nullcontext[SQLiteDatabase]:
            return nullcontext(private_store)

        monkeypatch.setattr('sys.argv', ['leaderboard', 'capture'])
        monkeypatch.setattr(d1, 'connect', connect)
        monkeypatch.setattr(
            leaderboard, '_public_families', lambda: [make_votes_family()]
        )
        monkeypatch.setattr(settlement, 'capture', invalid_snapshot)

        with pytest.raises(SystemExit) as caught:
            leaderboard.main()

        assert caught.value.code == (
            'Arena leaderboard `capture` failed while capturing snapshot for '
            '`writing-fixture` (snapshot validation failed).'
        )
        assert caught.value.__suppress_context__
        assert capsys.readouterr() == ('', '')

    def test_logs_fingerprint_mismatch_for_cross_store_spec_drift(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        private_store: SQLiteDatabase,
        arena_store: SQLiteDatabase,
    ) -> None:
        family = make_votes_family()
        system = ARENA_SYSTEMS[1]
        production_spec = make_spec(
            system,
            options={
                'api': 'openai-chat-completions',
                'effort': 'high',
                'max_output_tokens': 4096,
                'prompt_digest': None,
            },
        )
        private_spec = make_spec(
            system,
            options={
                'api': 'openai-chat-completions',
                'effort': 'medium',
                'max_output_tokens': 4096,
                'prompt_digest': None,
            },
        )
        production_pub = fingerprinted_publication(system, production_spec)
        private_pub = fingerprinted_publication(
            system, private_spec, target='private', case_id='held'
        )
        prepared_at = datetime(2000, 1, 1, tzinfo=UTC)
        stage_and_activate(arena_store, production_pub, prepared_at)
        stage_and_activate(private_store, private_pub, prepared_at)

        def connect(target: d1.TargetName) -> nullcontext[SQLiteDatabase]:
            return nullcontext(
                {'private': private_store, 'production': arena_store}[target]
            )

        monkeypatch.setattr('sys.argv', ['leaderboard', 'capture'])
        monkeypatch.setattr(d1, 'connect', connect)
        monkeypatch.setattr(leaderboard, '_public_families', lambda: [family])

        with pytest.raises(SystemExit) as caught:
            leaderboard.main()

        assert caught.value.code == (
            'Arena leaderboard `capture` failed while capturing snapshot for '
            '`writing-fixture` (fingerprint mismatch).'
        )
        assert caught.value.__suppress_context__
        assert capsys.readouterr() == ('', '')

    @pytest.mark.parametrize(
        ('error_type', 'category'),
        [
            (PublishedFingerprintError, 'published fingerprint mismatch'),
            (FingerprintMismatchError, 'fingerprint mismatch'),
            (InputError, 'input error'),
            (RuntimeError, 'unexpected error'),
            (OSError, 'unexpected error'),
        ],
    )
    def test_keeps_scoring_errors_out_of_public_logs(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        private_store: SQLiteDatabase,
        arena_store: SQLiteDatabase,
        error_type: type[Exception],
        category: str,
    ) -> None:
        family = make_votes_family()
        published = fingerprinted_publication(ARENA_SYSTEMS[1])
        captured = datetime(2000, 1, 1, tzinfo=UTC)
        stage_and_activate(arena_store, published, captured - timedelta(days=1))
        record_vote(
            arena_store, published, captured, actor='reader', age=timedelta(hours=1)
        )

        def connect(target: d1.TargetName) -> nullcontext[SQLiteDatabase]:
            return nullcontext(
                {'private': private_store, 'production': arena_store}[target]
            )

        monkeypatch.setattr('sys.argv', ['leaderboard', 'capture'])
        monkeypatch.setattr(d1, 'connect', connect)
        monkeypatch.setattr(leaderboard, '_public_families', lambda: [family])
        monkeypatch.setattr(
            settlement, 'score', Mock(side_effect=error_type('Private scoring detail.'))
        )

        with pytest.raises(SystemExit) as caught:
            leaderboard.main()

        assert caught.value.code == (
            'Arena leaderboard `capture` failed while scoring standings for '
            f'`writing-fixture` ({category}).'
        )
        assert caught.value.__suppress_context__
        assert capsys.readouterr() == ('', '')

    def test_keeps_missing_manifest_path_out_of_public_logs(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        private_store: SQLiteDatabase,
        tmp_path: Path,
    ) -> None:
        manifest = tmp_path / 'private-manifest.json'
        monkeypatch.setattr('sys.argv', ['leaderboard', 'mark', str(manifest)])
        monkeypatch.setattr(
            d1, 'connect', Mock(return_value=nullcontext(private_store))
        )

        with pytest.raises(SystemExit) as caught:
            leaderboard.main()

        assert caught.value.code == (
            'Arena leaderboard `mark` failed while reading manifest (input error).'
        )
        assert caught.value.__suppress_context__
        assert capsys.readouterr() == ('', '')

    @pytest.mark.parametrize(
        ('arguments', 'invocation'),
        [
            (['fake-secret'], 'leaderboard'),
            (['capture', 'fake-secret'], 'leaderboard capture'),
        ],
        ids=['unknown-command', 'extra-argument'],
    )
    def test_keeps_invalid_arguments_out_of_public_logs(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        arguments: list[str],
        invocation: str,
    ) -> None:
        monkeypatch.setattr('sys.argv', ['leaderboard', *arguments])

        with pytest.raises(SystemExit) as caught:
            leaderboard.main()

        assert caught.value.code == 2
        assert capsys.readouterr().err == (
            f'Arena `{invocation}` failed during argument parsing (input error).\n'
        )
