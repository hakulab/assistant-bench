import stat
from pathlib import Path

import pytest

from assistant_bench.paths import DATA_DIR_VAR, data_dir, write_atomically


class TestDataDir:
    @pytest.mark.parametrize(
        ('env', 'expected'),
        [
            ({DATA_DIR_VAR: 'scratch', 'XDG_DATA_HOME': 'xdg'}, 'scratch'),
            ({'XDG_DATA_HOME': 'xdg'}, 'xdg/assistant-bench'),
            ({}, '.local/share/assistant-bench'),
        ],
        ids=['bench-variable', 'xdg-data-home', 'home-directory'],
    )
    def test_prefers_the_bench_variable_then_xdg_data_home_then_home(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        env: dict[str, str],
        expected: str,
    ) -> None:
        monkeypatch.delenv(DATA_DIR_VAR, raising=False)
        monkeypatch.delenv('XDG_DATA_HOME', raising=False)
        monkeypatch.setenv('HOME', str(tmp_path))
        for name, value in env.items():
            monkeypatch.setenv(name, str(tmp_path / value))

        path = data_dir()

        assert path == tmp_path / expected


class TestWriteAtomically:
    @pytest.mark.parametrize(
        ('content', 'expected'),
        [
            ('hello\n', b'hello\n'),
            (b'\x00\x01\xff', b'\x00\x01\xff'),
        ],
        ids=['text', 'bytes'],
    )
    def test_writes_text_and_bytes_creating_parent_directories(
        self, tmp_path: Path, content: str | bytes, expected: bytes
    ) -> None:
        path = tmp_path / 'nested' / 'artifact'

        write_atomically(path, content)

        assert path.read_bytes() == expected
        assert list(path.parent.iterdir()) == [path]

    def test_applies_mode_to_the_written_file(self, tmp_path: Path) -> None:
        path = tmp_path / 'tool'

        write_atomically(path, b'#!/bin/sh\n', mode=0o755)

        assert path.read_bytes() == b'#!/bin/sh\n'
        assert stat.S_IMODE(path.stat().st_mode) == 0o755
        assert list(tmp_path.iterdir()) == [path]

    def test_keeps_the_old_file_when_the_write_fails(self, tmp_path: Path) -> None:
        path = tmp_path / 'f.jsonl'
        path.write_text('old\n')

        with pytest.raises(UnicodeEncodeError):
            write_atomically(path, 'new\n\ud800')

        assert path.read_text() == 'old\n'
        assert list(tmp_path.iterdir()) == [path]

    def test_keeps_the_old_file_and_cleans_up_when_chmod_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / 'tool'
        path.write_bytes(b'old')

        def fail_chmod(_path: str, _mode: int) -> None:
            raise OSError('chmod failed')

        monkeypatch.setattr('assistant_bench.paths.os.chmod', fail_chmod)

        with pytest.raises(OSError, match='chmod failed'):
            write_atomically(path, b'new', mode=0o755)

        assert path.read_bytes() == b'old'
        assert list(tmp_path.iterdir()) == [path]
