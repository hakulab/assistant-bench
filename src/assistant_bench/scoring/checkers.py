"""Deterministic checks of authored Markdown, separate from generation identity."""

import re
import unicodedata
from collections.abc import Sequence, Set as AbstractSet

from markdown_it import MarkdownIt
from markdown_it.rules_core.normalize import NEWLINES_RE
from markdown_it.rules_inline.state_inline import StateInline
from markdown_it.token import Token
from markdown_it.tree import SyntaxTreeNode
from pydantic import BaseModel, ConfigDict

from assistant_bench.families import CheckContext, CheckRule
from assistant_bench.scoring.gates import MARKDOWN_FENCES, PROSE_FENCES, is_prose_fence


REVISION = 'format-3'
_MARKDOWN = MarkdownIt('commonmark', {'html': False})
_TREE_COMMENT = re.compile(r'\S([ \t]+)(#.*)$')


class Checks(BaseModel):
    """A collection-time verdict for each applicable rule at one grader revision."""

    model_config = ConfigDict(extra='forbid', frozen=True)

    revision: str
    rules: dict[CheckRule, bool]

    @property
    def passed(self) -> bool:
        return bool(self.rules) and all(self.rules.values())


def evaluate(context: CheckContext, text: str | None, *, completed: bool) -> Checks:
    """Check one response. An incomplete or prose-free reply fails every rule."""
    source = text or ''
    prose_source = source
    quote_boundary = '\x1e'
    while quote_boundary in source:
        quote_boundary += '\x1e'
    for quote in context.quoted_input:
        prose_source = prose_source.replace(
            quote, re.sub(r'[^\n]', quote_boundary, quote)
        )
    fences = MARKDOWN_FENCES if context.kind == 'directory-tree' else PROSE_FENCES
    documents = _documents(source, fences=fences)
    prose_documents = (
        _documents(prose_source, _quoted_markdown(quote_boundary), fences=fences)
        if context.quoted_input
        else documents
    )
    prose = [span for _, tokens in prose_documents for span in _prose(tokens)]
    tree_lines = [
        line
        for _, tokens in documents
        for token in tokens
        if token.type in {'fence', 'code_block'} and not is_prose_fence(token, fences)
        for line in token.content.splitlines()
    ]
    has_content = any(span.strip() for span in prose) or (
        context.kind == 'directory-tree' and any(line.strip() for line in tree_lines)
    )
    valid = completed and has_content
    verdicts: dict[CheckRule, bool] = {}
    for rule in context.rules:
        match rule:
            case 'ellipsis':
                passed = all('…' not in span for span in prose)
            case 'han-punctuation':
                passed = all(_han_punctuation(span) for span in prose)
            case 'curly-quotes':
                passed = all(
                    not any(character in span for character in '‘’“”') for span in prose
                )
            case 'paragraph-lines':
                passed = all(
                    token.map is None or token.map[1] - token.map[0] == 1
                    for _, tokens in documents
                    for token in tokens
                    if token.type == 'paragraph_open'
                )
            case 'list-spacing':
                passed = all(_list_spacing(raw, tokens) for raw, tokens in documents)
            case 'tree-comments':
                comments = [
                    match
                    for line in tree_lines
                    if (match := _TREE_COMMENT.search(line)) is not None
                ]
                passed = (
                    len(comments) >= 2
                    and len({match.start(2) for match in comments}) == 1
                    and all(
                        len(match[1]) >= 3 and '\t' not in match[1]
                        for match in comments
                    )
                )
            case 'forbidden-marker':
                assert context.forbidden_marker is not None
                passed = context.forbidden_marker not in (text or '')
        verdicts[rule] = valid and passed
    return Checks(revision=REVISION, rules=verdicts)


def _quoted_markdown(boundary: str) -> MarkdownIt:
    """Recognize a trusted quote marker chosen absent from the response."""
    markdown = MarkdownIt('commonmark', {'html': False})

    def quoted_input(state: StateInline, silent: bool) -> bool:
        if state.pos + len(boundary) > state.posMax or not state.src.startswith(
            boundary, state.pos
        ):
            return False
        if not silent:
            state.push('quoted_input', '', 0)
        state.pos += len(boundary)
        return True

    markdown.inline.ruler.before('text', 'quoted_input', quoted_input)
    markdown.inline.add_terminator_char(boundary[0])
    return markdown


def _documents(
    source: str,
    markdown: MarkdownIt = _MARKDOWN,
    *,
    fences: AbstractSet[str] = PROSE_FENCES,
) -> list[tuple[str, list[Token]]]:
    tokens = markdown.parse(source)
    documents = [(source, tokens)]
    for token in tokens:
        if is_prose_fence(token, fences):
            documents.extend(_documents(token.content, markdown, fences=fences))
    return documents


def _prose(tokens: Sequence[Token]) -> list[str]:
    spans: list[str] = []
    for token in tokens:
        if token.type != 'inline':
            continue
        parts: list[str] = []
        for child in token.children or []:
            if child.type == 'text':
                parts.append(child.content)
            elif child.type in {'softbreak', 'hardbreak'}:
                parts.append('\n')
            elif child.type in {'code_inline', 'image', 'quoted_input'}:
                spans.append(''.join(parts))
                parts = []
        spans.append(''.join(parts))
    return spans


def _han_punctuation(span: str) -> bool:
    compact = ''.join(span.split())
    return not any(
        punctuation in ',.:' and _han(before) and _han(after)
        for before, punctuation, after in zip(
            compact, compact[1:], compact[2:], strict=False
        )
    )


def _list_spacing(source: str, tokens: Sequence[Token]) -> bool:
    lines = NEWLINES_RE.split(source)
    tree = SyntaxTreeNode([token for token in tokens if token.type != 'inline'])
    for listing in tree.walk(include_self=False):
        if listing.type not in {'bullet_list', 'ordered_list'}:
            continue

        item_blocks: list[tuple[int, list[tuple[str, int]]]] = []
        for item in listing.children:
            assert item.map is not None
            blocks = [
                (block.type, positions[0])
                for block in item.children
                if (positions := block.map) is not None
            ]
            item_blocks.append((item.map[0], blocks))

        loose = any(
            len(blocks) > 1 or any(kind != 'paragraph' for kind, _ in blocks)
            for _, blocks in item_blocks
        )
        if any(_blank(lines[start - 1]) != loose for start, _ in item_blocks[1:]):
            return False
        if loose and any(
            start != item_start and not _blank(lines[start - 1])
            for item_start, blocks in item_blocks
            for _, start in blocks
        ):
            return False
    return True


def _blank(line: str) -> bool:
    return re.fullmatch(r'[ \t]*(?:>[ \t]*)*', line) is not None


def _han(character: str) -> bool:
    return unicodedata.name(character, '').startswith(
        ('CJK UNIFIED IDEOGRAPH-', 'CJK COMPATIBILITY IDEOGRAPH-')
    )
