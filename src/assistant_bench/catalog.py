"""Systems under test, resolved against the built-in model catalog."""

import difflib
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    model_validator,
)

from assistant_bench.generation import Generation, load_generation
from assistant_bench.messages import InputError, code, validated_toml
from assistant_bench.paths import REPO_ROOT


MODELS_FILE = 'models.toml'
SYSTEMS_FILE = 'systems.toml'
Api = Literal['openai-chat-completions', 'openai-responses', 'anthropic-messages']
type SystemKey = Annotated[str, StringConstraints(pattern=r'^[a-z0-9][a-z0-9.-]*$')]
type ModelKey = SystemKey
type NonEmptyStr = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1)
]
type DisplayName = NonEmptyStr
type Rate = Annotated[float, Field(ge=0, allow_inf_nan=False)]


# --------------------------------------------------------------------------------------
# Model Catalog
# --------------------------------------------------------------------------------------


class Price(BaseModel):
    """Token prices in USD per million tokens."""

    model_config = ConfigDict(extra='forbid', frozen=True)

    input: Rate
    output: Rate
    cache_read: Rate
    cache_write: Rate | None = None

    def cost(
        self,
        input_tokens: float,
        cached_tokens: float,
        output_tokens: float,
        cache_write_tokens: float = 0,
    ) -> float | None:
        """Return the USD cost of the tokens. Input tokens include the cached ones."""
        if cache_write_tokens and self.cache_write is None:
            return None
        return (
            (input_tokens - cached_tokens - cache_write_tokens) * self.input
            + cached_tokens * self.cache_read
            + cache_write_tokens * (self.cache_write or 0)
            + output_tokens * self.output
        ) / 1_000_000

    def full_context_ceiling(
        self, context_window: int, max_output_tokens: int
    ) -> float:
        """Price a full input and output allowance at the highest known rates."""
        input_rate = max(self.input, self.cache_read, self.cache_write or 0)
        return (
            context_window * input_rate + max_output_tokens * self.output
        ) / 1_000_000


class CatalogModel(BaseModel):
    """One model entry from `models.toml`."""

    model_config = ConfigDict(extra='forbid', frozen=True)

    vendor: NonEmptyStr
    apis: tuple[Api, ...] = Field(min_length=1)
    context_window: int = Field(gt=0)
    max_output_tokens: int = Field(gt=0)
    efforts: tuple[NonEmptyStr, ...] | None = Field(default=None, min_length=1)
    route: NonEmptyStr | None = None
    price: Price | None = None

    @model_validator(mode='after')
    def _check_model(self) -> Self:
        if self.max_output_tokens >= self.context_window:
            raise ValueError('`max_output_tokens` must be less than `context_window`')
        if len(set(self.apis)) != len(self.apis):
            raise ValueError('`apis` must not repeat entries')
        if self.efforts is not None and len(set(self.efforts)) != len(self.efforts):
            raise ValueError('`efforts` must not repeat entries')
        return self


_MODELS = TypeAdapter(
    dict[ModelKey, CatalogModel], config=ConfigDict(title=MODELS_FILE)
)


def load_models(
    path: Path | None = None, *, root: Path = REPO_ROOT
) -> dict[str, CatalogModel]:
    path = root / MODELS_FILE if path is None else path
    return parse_models(path.read_text())


def parse_models(document: str) -> dict[str, CatalogModel]:
    return validated_toml(_MODELS, document, f'`{MODELS_FILE}`')


# --------------------------------------------------------------------------------------
# Systems
# --------------------------------------------------------------------------------------


class SystemConfig(BaseModel):
    """One canonical model and effort from `systems.toml`."""

    model_config = ConfigDict(extra='forbid')

    model: str
    api: Api = 'openai-chat-completions'
    effort: str | None = None
    display_name: DisplayName


class SystemAlias(BaseModel):
    """A family-local configuration for a canonical model and effort."""

    model_config = ConfigDict(extra='forbid', frozen=True)

    model_effort: SystemKey
    condition: SystemKey
    api: Api | None = None
    prompt: NonEmptyStr | None = None
    """Path relative to the family's directory whose text becomes the system message."""

    harness: NonEmptyStr | None = None
    version: Annotated[str, StringConstraints(pattern=r'^\d+\.\d+\.\d+$')] | None = None

    display_name: DisplayName
    """Public label the site and reports show."""

    @model_validator(mode='after')
    def _check_variant(self) -> Self:
        if (self.harness is None) != (self.version is None):
            raise ValueError('`harness` and `version` must be set together')
        if self.prompt is not None and self.harness is not None:
            raise ValueError('`prompt` and `harness` cannot be set together')
        if self.condition == 'default' and (
            self.prompt is not None or self.harness is not None
        ):
            raise ValueError('`default` is reserved for the canonical configuration')
        return self


_CONFIGS = TypeAdapter(
    dict[SystemKey, SystemConfig], config=ConfigDict(title=SYSTEMS_FILE)
)


class SystemIdentity(BaseModel):
    """The generation facts a harness builds its agent kwargs from."""

    model_config = ConfigDict(frozen=True)

    model: str
    route: str
    api: Api
    max_output_tokens: int = Field(gt=0)
    """Configured completion allowance, including reasoning tokens."""

    context_window: int = Field(gt=0)
    """Configured context capacity for the agent's native context management."""

    effort: str | None
    prompt: str | None
    harness: str
    version: str | None = None
    generation: Generation
    """Captured revision metadata, unchanged when another runtime resolves systems."""

    @model_validator(mode='after')
    def _check_capacity(self) -> Self:
        if self.max_output_tokens >= self.context_window:
            raise ValueError('`max_output_tokens` must be less than `context_window`')
        return self


class System(SystemIdentity):
    """An admitted runnable identity and its public labels and prices."""

    name: str
    """Storage key used in trial locks and report records."""

    display_name: str
    """Public label, excluded from the fingerprint."""

    price: Price | None
    vendor: str
    supported_apis: tuple[Api, ...] = ()
    model_effort: str | None = None
    condition: str = 'default'

    @property
    def canonical_name(self) -> str:
        return self.model_effort or self.name

    def public_id(self, family: str) -> str:
        return f'{family}/{self.canonical_name}'


def format_system_label(name: str, condition: str | None = None) -> str:
    """Format a backticked system identifier and optional condition."""
    label = f'`{name}`'
    return label if condition is None else f'{label} (condition `{condition}`)'


def system_label(system: System, family: str | None = None) -> str:
    """Format a system for CLI and canary messages, optionally scoped to a family."""
    name = system.public_id(family) if family is not None else system.canonical_name
    condition = system.condition if system.condition != 'default' else None
    return format_system_label(name, condition)


def load_systems(
    models: Mapping[str, CatalogModel] | None = None,
    path: Path | None = None,
    *,
    root: Path = REPO_ROOT,
) -> dict[str, System]:
    resolved_models = load_models(root=root) if models is None else models
    path = root / SYSTEMS_FILE if path is None else path
    return parse_systems(resolved_models, path.read_text(), load_generation(root))


def parse_systems(
    models: Mapping[str, CatalogModel], document: str, generation: Generation
) -> dict[str, System]:
    """Resolve every table of a `systems.toml` document.

    Raises
    ------
    InputError
        The document does not parse or validate, a table fails to resolve,
        two systems share a display name, or two tables define the same
        model and effort.
    """
    configs = parse_system_configs(document)
    owners: dict[str, str] = {}
    pairs: dict[tuple[str, str | None], str] = {}
    for name, config in configs.items():
        owner = owners.setdefault(config.display_name, name)
        if owner != name:
            raise InputError(
                f'Systems `{owner}` and `{name}` share the display name '
                f'`{config.display_name}`. Set a distinct `display_name`.'
            )
        owner = pairs.setdefault((config.model, config.effort), name)
        if owner != name:
            raise InputError(
                f'Systems `{owner}` and `{name}` define the same model and effort.'
            )

    return {
        name: resolve_system(name, config, models, generation)
        for name, config in configs.items()
    }


def parse_system_configs(document: str) -> dict[str, SystemConfig]:
    return validated_toml(_CONFIGS, document, f'`{SYSTEMS_FILE}`')


def resolve_system(
    name: str,
    config: SystemConfig,
    models: Mapping[str, CatalogModel],
    generation: Generation,
) -> System:
    """Resolve a system, requiring the effort its catalog model accepts.

    Raises
    ------
    InputError
        The model, the API, or the effort is unknown, or the model's effort
        rules do not fit.
    """
    entry = _catalog_model(name, config.model, models)
    if config.api not in entry.apis:
        raise InputError(
            f'System `{name}`: API `{config.api}` is not one of {code(entry.apis)}.'
        )

    if config.api == 'anthropic-messages' and entry.efforts is None:
        raise InputError(
            f"System `{name}`: native Messages requires the catalog model's "
            'effort rules.'
        )
    _check_effort(name, config.effort, entry.efforts)

    route = entry.route or config.model
    return System(
        generation=generation,
        model=config.model,
        route=route,
        api=config.api,
        max_output_tokens=entry.max_output_tokens,
        context_window=entry.context_window,
        effort=config.effort,
        prompt=None,
        harness='generate',
        name=name,
        display_name=config.display_name,
        price=_price(entry.price),
        vendor=entry.vendor,
        supported_apis=entry.apis,
    )


def resolve_alias(
    name: str, alias: SystemAlias, base: System, *, prompt_root: Path
) -> System:
    """Resolve a family alias against its canonical system.

    Keeps the alias's storage key while applying the family-local display name,
    condition, API, prompt, or installed harness.

    Raises
    ------
    InputError
        The overridden API is unsupported by the catalog model, native Messages
        is chosen for a model without effort rules, or the prompt is
        unavailable.
    """
    api = alias.api or base.api
    if alias.api is not None and api not in base.supported_apis:
        raise InputError(
            f'System `{name}`: API `{api}` is not one of {code(base.supported_apis)}.'
        )
    if api == 'anthropic-messages' and base.effort is None:
        raise InputError(
            f"System `{name}`: native Messages requires the catalog model's "
            'effort rules.'
        )
    return base.model_copy(
        update={
            'name': name,
            'display_name': alias.display_name,
            'model_effort': alias.model_effort,
            'condition': alias.condition,
            'api': api,
            'prompt': _prompt(name, alias.prompt, prompt_root),
            'harness': alias.harness or base.harness,
            'version': alias.version,
        }
    )


def _catalog_model(
    name: str, model: str, models: Mapping[str, CatalogModel]
) -> CatalogModel:
    entry = models.get(model)
    if entry is None:
        close = difflib.get_close_matches(model, models)
        hint = f' Check it against {code(close)}.' if close else ''
        raise InputError(
            f'System `{name}`: model `{model}` is not in `{MODELS_FILE}`.{hint}'
        )
    return entry


def _prompt(name: str, reference: str | None, prompt_root: Path) -> str | None:
    if reference is None:
        return None
    relative = Path(reference)
    if relative.is_absolute() or '..' in relative.parts:
        raise InputError(
            f'System `{name}`: prompt `{reference}` must be a path inside the '
            "family's directory."
        )
    base = prompt_root.resolve()
    candidate = (prompt_root / relative).resolve()
    if not candidate.is_relative_to(base):
        raise InputError(
            f'System `{name}`: prompt `{reference}` must stay inside the '
            "family's directory."
        )
    if not candidate.is_file():
        raise InputError(f'System `{name}`: prompt file `{reference}` does not exist.')
    text = candidate.read_text().strip()
    if not text:
        raise InputError(f'System `{name}`: prompt file `{reference}` is empty.')
    return text


def _check_effort(
    name: str,
    effort: str | None,
    efforts: tuple[str, ...] | None,
) -> None:
    if efforts is None:
        if effort is not None:
            raise InputError(f'System `{name}`: the model takes no effort.')
    elif effort is None:
        raise InputError(f'System `{name}`: the model requires an effort.')
    elif effort not in efforts:
        raise InputError(
            f'System `{name}`: effort `{effort}` is not one of {code(efforts)}.'
        )


def _price(price: Price | None) -> Price | None:
    # Unbilled models price base rates at zero, which report as unpriced.
    if price is None or not (price.input or price.output or price.cache_read):
        return None
    return price
