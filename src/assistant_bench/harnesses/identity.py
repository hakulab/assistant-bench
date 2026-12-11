"""Canonical generation identity specs, pool digests, and structured diffs."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Annotated, Any, cast

from pydantic import BaseModel, ConfigDict, Field

from assistant_bench.messages import InputError


type SpecKey = Annotated[str, Field(min_length=1)]
type SpecValue = str | int | bool | None | dict[SpecKey, int]

IGNORED_SPEC_PATHS: tuple[str, ...] = ()
"""Dotted paths stripped from `GenerationSpec` before hashing and diffing."""

_ABSENT = object()


class FingerprintMismatchError(InputError):
    """A conflict between recorded and current generation specs or fingerprints."""


class GenerationSpec(BaseModel):
    """Behavior-shaping generation settings for one system configuration."""

    model_config = ConfigDict(extra='forbid', frozen=True)

    harness: str = Field(min_length=1)
    model: str = Field(min_length=1)
    version: str = Field(min_length=1)
    options: dict[SpecKey, SpecValue]


def prompt_digest(prompt: str | None) -> str | None:
    """Return the SHA-256 hex digest of a system prompt, or null when absent."""
    if prompt is None:
        return None
    return hashlib.sha256(prompt.encode()).hexdigest()


def canonical_spec_dict(spec: GenerationSpec) -> dict[str, Any]:
    """Return the spec's JSON dict with every `IGNORED_SPEC_PATHS` entry removed."""
    data = spec.model_dump(mode='json')
    for path in IGNORED_SPEC_PATHS:
        drop_spec_path(data, path.split('.'))
    return data


def canonical_spec_json(spec: GenerationSpec) -> str:
    """Return the minified, sorted-key canonical JSON of `spec`."""
    return json.dumps(
        canonical_spec_dict(spec),
        sort_keys=True,
        separators=(',', ':'),
        ensure_ascii=False,
    )


def specs_json(specs: Mapping[str, GenerationSpec] | None) -> str:
    """Return minified, sorted-key JSON encoding a system-to-spec mapping."""
    payload = (
        {name: spec.model_dump(mode='json') for name, spec in sorted(specs.items())}
        if specs
        else {}
    )
    return json.dumps(
        payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False
    )


def pool_digest(spec: GenerationSpec) -> str:
    """Return the 16-hex-character pool digest derived from `spec`."""
    return hashlib.sha256(canonical_spec_json(spec).encode()).hexdigest()[:16]


def resolve_pool_digest(
    *, spec: GenerationSpec | None, fingerprint: str | None
) -> str | None:
    """Derive the pool digest from `spec` when present, else keep `fingerprint`."""
    if spec is not None:
        return pool_digest(spec)
    return fingerprint


def kwargs_pool_digest(kwargs: Mapping[str, Any]) -> str | None:
    """Derive the pool digest from agent kwargs (`spec` first, else `fingerprint`)."""
    if (raw_spec := kwargs.get('spec')) is not None:
        return pool_digest(GenerationSpec.model_validate(raw_spec))
    if isinstance(raw_fp := kwargs.get('fingerprint'), str):
        return raw_fp
    return None


def spec_diff(recorded: GenerationSpec, current: GenerationSpec) -> str:
    """Return a compact, secret-free sorted `path: old -> new` diff of two specs."""
    left = _flatten(canonical_spec_dict(recorded))
    right = _flatten(canonical_spec_dict(current))
    changes: list[str] = []
    for path in sorted(left.keys() | right.keys()):
        old = left.get(path, _ABSENT)
        new = right.get(path, _ABSENT)
        if old != new or type(old) is not type(new):
            changes.append(f'{path}: {_format_value(old)} -> {_format_value(new)}')
    return ', '.join(changes)


def spec_diff_detail(
    recorded: GenerationSpec | None, current: GenerationSpec | None
) -> str:
    """Return ` (<diff>)` when both specs exist and differ, or an empty string."""
    if recorded is None or current is None:
        return ''
    diff = spec_diff(recorded, current)
    return f' ({diff})' if diff else ''


def drop_spec_path(mapping: dict[str, Any], parts: Sequence[str]) -> None:
    """Remove a dotted key path from a nested dict in place when present."""
    if not parts:
        return
    head, *tail = parts
    if head not in mapping:
        return
    if not tail:
        mapping.pop(head, None)
        return
    child = mapping[head]
    if isinstance(child, dict):
        drop_spec_path(cast(dict[str, Any], child), tail)


def _flatten(mapping: Mapping[str, Any], prefix: str = '') -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in mapping.items():
        path = f'{prefix}.{key}' if prefix else key
        if isinstance(value, dict) and value:
            flat.update(_flatten(cast(Mapping[str, Any], value), path))
        else:
            flat[path] = value
    return flat


def _format_value(value: Any) -> str:
    if value is _ABSENT:
        return '<absent>'
    return json.dumps(value, sort_keys=True, ensure_ascii=False)
