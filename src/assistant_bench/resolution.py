"""Family system resolution, alias validation, and harness checks."""

from collections.abc import Mapping
from typing import assert_never

from assistant_bench.catalog import (
    SYSTEMS_FILE,
    System,
    SystemIdentity,
    resolve_alias,
)
from assistant_bench.families import (
    CheckersSettings,
    Family,
    TaskTestsSettings,
    VotesSettings,
    family_names,
    load_family,
)
from assistant_bench.harnesses import HARNESSES, fingerprint
from assistant_bench.messages import InputError, code


def runnable_systems(systems: Mapping[str, System]) -> dict[str, list[System]]:
    """Map each family to its runnable systems as the family runs them."""
    return {
        name: resolve_family_systems(load_family(name), systems)
        for name in family_names()
    }


def resolve_family_systems(
    family: Family,
    systems: Mapping[str, System],
) -> list[System]:
    """Resolve, validate, and finalize a family's runnable systems.

    Raises
    ------
    InputError
        A listed key is unknown, an alias shadows a canonical key, a display
        name or `(public_id, condition)` repeats, a harness or pair check
        fails, or two conditions of the same canonical system resolve to the
        same fingerprint.
    """
    listed = listed_systems(family, systems)
    check_systems(family, listed)
    resolved = family_systems(family, listed)
    bindings: dict[tuple[str, str], System] = {}
    for system in resolved:
        binding = (system.canonical_name, fingerprint(system))
        previous = bindings.setdefault(binding, system)
        if previous is not system:
            raise InputError(
                f'Family `{family.name}` binds `{system.public_id(family.name)}` '
                f'conditions `{previous.condition}` and `{system.condition}` to the '
                f'same fingerprint `{binding[1]}`.'
            )
    return resolved


def listed_systems(
    family: Family,
    systems: Mapping[str, System],
) -> list[System]:
    """Resolve the family's listed storage keys against the canonical systems."""
    aliases = family.settings.system_aliases
    shadowed = aliases.keys() & systems.keys()
    if shadowed:
        raise InputError(
            f'Family `{family.name}` has system aliases {code(sorted(shadowed))} '
            f'that shadow canonical keys in `{SYSTEMS_FILE}`.'
        )
    unknown = list(
        dict.fromkeys(
            key
            for name in family.settings.systems
            if (key := aliases[name].model_effort if name in aliases else name)
            not in systems
        )
    )
    if unknown:
        raise InputError(
            f'Family `{family.name}` lists {code(unknown)}, which '
            f'`{SYSTEMS_FILE}` does not define. Fix '
            f'`families/{family.name}/family.toml` or add the system table.'
        )
    listed: list[System] = []
    conditions: set[tuple[str, str]] = set()
    labels: set[str] = set()
    for name in family.settings.systems:
        if (alias := aliases.get(name)) is None:
            system = systems[name]
        else:
            system = resolve_alias(
                name,
                alias,
                systems[alias.model_effort],
                prompt_root=family.source_root / family.name,
            )

        identity = (system.public_id(family.name), system.condition)
        if identity in conditions:
            raise InputError(
                f'System `{identity[0]}` repeats the `{identity[1]}` condition.'
            )
        if system.display_name in labels:
            raise InputError(
                f'Family `{family.name}` repeats the display name '
                f'`{system.display_name}`.'
            )
        conditions.add(identity)
        labels.add(system.display_name)
        listed.append(system)
    return listed


def check_systems(family: Family, systems: list[System]) -> None:
    """Check the family's harness, checker pairs, and each system's compatibility.

    Raises
    ------
    InputError
        The harness is one `check_harness` refuses, a system names an unknown
        or incompatible harness, version, API, or environment, a pair check
        fails, or a system has a prompt that its harness cannot send.
    """
    check_harness(family)
    match family.settings:
        case CheckersSettings():
            by_name = {system.name: system for system in systems}
            fields = SystemIdentity.model_fields.keys() - {'prompt'}
            for pair in family.settings.pairs:
                bare, instructed = by_name[pair.bare], by_name[pair.prompted]
                if (
                    bare.prompt is not None
                    or instructed.prompt is None
                    or bare.model_dump(include=fields)
                    != instructed.model_dump(include=fields)
                ):
                    raise InputError(
                        f'Family `{family.name}`: `{pair.bare}` and '
                        f'`{pair.prompted}` must differ only by the added prompt '
                        'and public labels.'
                    )
        case VotesSettings() | TaskTestsSettings():
            pass
        case _:
            assert_never(family.settings)
    for system in family_systems(family, systems):
        harness = HARNESSES.get(system.harness)
        if harness is None:
            raise InputError(
                f'System `{system.name}`: harness `{system.harness}` is not one of '
                f'{code(HARNESSES)}.'
            )
        if system.version is not None and not harness.installed:
            installed = [name for name, entry in HARNESSES.items() if entry.installed]
            raise InputError(
                f'System `{system.name}`: harness `{system.harness}` is not an '
                f'installed harness. Choose among {code(installed)}.'
            )
        if family.source != 'tasks' and not harness.single_call:
            raise InputError(
                f'Family `{family.name}`: system `{system.name}` uses '
                f'`{system.harness}`, which requires a task environment.'
            )
        if system.api not in harness.apis:
            raise InputError(
                f'System `{system.name}`: harness `{system.harness}` accepts '
                f'{code(harness.apis)} (got `{system.api}`).'
            )
        if harness.installed and system.version is None:
            raise InputError(
                f'System `{system.name}`: set its `harness` and pinned `version` '
                'in `family.toml`.'
            )
        if system.prompt is not None and not harness.sends_prompt:
            raise InputError(
                f'Family `{family.name}` lists {code([system.name])}, whose prompt the '
                f'`{system.harness}` harness cannot send. Remove them from `systems`.'
            )


def check_harness(family: Family) -> None:
    """Check that a task family's harness can solve its tasks.

    Raises
    ------
    InputError
        The family names an unknown harness or a single-call one.
    """
    harness = family.settings.harness
    if harness is None:
        return
    if harness not in HARNESSES:
        raise InputError(
            f'Family `{family.name}`: harness `{harness}` is not one of '
            f'{code(HARNESSES)}.'
        )
    if HARNESSES[harness].single_call:
        agents = [name for name, entry in HARNESSES.items() if not entry.single_call]
        raise InputError(
            f'Family `{family.name}`: harness `{harness}` makes one request and '
            f"never acts in a task's environment, so choose among {code(agents)}."
        )


def family_systems(family: Family, systems: list[System]) -> list[System]:
    """Return the systems as the family runs them.

    A task family's default harness applies to systems without an explicit
    family-configured harness. A case family keeps each system as it resolves.
    """
    harness = family.settings.harness
    if harness is None:
        return systems
    return [
        system
        if system.harness != 'generate' or system.version is not None
        else system.model_copy(update={'harness': harness})
        for system in systems
    ]
