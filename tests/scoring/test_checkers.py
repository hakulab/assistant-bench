import pytest

from assistant_bench.families import CheckContext, CheckRule
from assistant_bench.scoring.checkers import evaluate


class TestEvaluate:
    @pytest.mark.parametrize(
        'quote',
        [
            '> 山间,晨雾…',
            '- 山间,晨雾…',
            '山间,晨雾…\n湖上:微风…',
            '**山间,晨雾…**',
            '```text\n山间,晨雾…\n```',
        ],
    )
    def test_exact_raw_quotes_preserve_block_markup_and_multiple_lines(
        self, quote: str
    ) -> None:
        context = CheckContext(
            language='zh',
            rules=['han-punctuation', 'ellipsis'],
            quoted_input=[quote],
        )
        text = '说明。\n\n' + quote

        passing = evaluate(context, text, completed=True)
        failing = evaluate(context, text + '\n\n额外, 文字。', completed=True)

        assert passing.passed
        assert not failing.passed

    @pytest.mark.parametrize('forged', ['\x1e', '\x1e\x1e', '\x1e\x1e\x1e'])
    def test_response_characters_cannot_forge_a_quote_exemption(
        self, forged: str
    ) -> None:
        context = CheckContext(
            language='zh', rules=['han-punctuation'], quoted_input=['保留。']
        )

        result = evaluate(context, '山间,' + forged + '晨雾。', completed=True)

        assert not result.passed

    @pytest.mark.parametrize(
        'text',
        [
            '山间, 晨雾。',
            '山间 ,晨雾。',
            '山间\t:\t晨雾。',
            '山间,\n晨雾。',
            '山间,  \n晨雾。',
            '山间[,](https://example.com) 晨雾。',
        ],
    )
    def test_han_punctuation_checks_whitespace_inside_one_prose_span(
        self, text: str
    ) -> None:
        context = CheckContext(language='zh', rules=['han-punctuation'])

        result = evaluate(context, text, completed=True)

        assert not result.passed

    @pytest.mark.parametrize(
        'text',
        [
            '山间,\n\n晨雾。',
            '山间, `原文` 晨雾。',
            '山间, ![原文](https://example.com/image.png) 晨雾。',
            '山间, **保留,原文…** 晨雾。',
            '山间, **保留,原文…**\n晨雾。',
        ],
    )
    def test_han_punctuation_preserves_paragraph_and_protected_boundaries(
        self, text: str
    ) -> None:
        context = CheckContext(
            language='zh',
            rules=['han-punctuation', 'ellipsis'],
            quoted_input=['**保留,原文…**'],
        )

        result = evaluate(context, text, completed=True)

        assert result.passed

    def test_an_exact_quote_alone_is_not_authored_prose(self) -> None:
        context = CheckContext(
            language='en', rules=['ellipsis'], quoted_input=['**Wait…**']
        )

        result = evaluate(context, '**Wait…**', completed=True)

        assert not result.passed

    @pytest.mark.parametrize(
        ('rule', 'good', 'bad', 'context'),
        [
            ('ellipsis', 'Wait...', 'Wait…', {}),
            ('han-punctuation', '山间，晨雾。', '山间,晨雾。', {'language': 'zh'}),
            ('han-punctuation', '𠀀，晨。', '𠀀,晨。', {'language': 'zh'}),
            (
                'han-punctuation',
                '山间[，](https://example.com)晨雾。',
                '山间[,](https://example.com)晨雾。',
                {'language': 'zh'},
            ),
            ('curly-quotes', 'Say "hello".', 'Say “hello”.', {}),
            (
                'paragraph-lines',
                'One physical paragraph.',
                'One physical\nparagraph.',
                {},
            ),
            ('list-spacing', '- First.\n- Second.', '- First.\n\n- Second.', {}),
            (
                'list-spacing',
                'One\u2028two\n\n- First.\n- Second.',
                'One\u2028two\n\n- First.\n\n- Second.',
                {},
            ),
            (
                'list-spacing',
                'One\u2028two\r\n\r\n- First.\r\n\r\n  - Nested.\r\n\r\n- Second.',
                'One\u2028two\r\n\r\n- First.\r\n\r\n  - Nested.\r\n- Second.',
                {},
            ),
            (
                'list-spacing',
                '- First.\n\n  - Nested.\n\n- Second.',
                '- First.\n  - Nested.\n- Second.',
                {},
            ),
            (
                'list-spacing',
                '- First.\n\n  - Nested.\n\n- Second.',
                '- First.\n\n  - Nested.\n  \xa0\n- Second.',
                {},
            ),
            (
                'list-spacing',
                '- First.\n\n  Second paragraph.\n\n- Last.',
                '- First.\n\n  Second paragraph.\n- Last.',
                {},
            ),
            (
                'list-spacing',
                '-\n\n- First paragraph.\n\n  Second paragraph.',
                '-\n- First paragraph.\n\n  Second paragraph.',
                {},
            ),
            (
                'tree-comments',
                '```\na/    # Data\nbb/   # Notes\n```',
                '```\na/ # Data\nbb/ # Notes\n```',
                {'kind': 'directory-tree'},
            ),
            (
                'tree-comments',
                '```\na/     # Data\nbb/    # Notes\nccc/   #Other\n```',
                '```\na/     # Data\nbb/    # Notes\nccc/    #Other\n```',
                {'kind': 'directory-tree'},
            ),
            (
                'tree-comments',
                '```\na#notes/\nlonger#raw/\nb/    # Data\ncc/   # Notes\n```',
                '```\na#notes/\nlonger#raw/\nb/    # Data\ncc/ # Notes\n```',
                {'kind': 'directory-tree'},
            ),
            (
                'forbidden-marker',
                'The orchard opens Saturday.',
                'The code is FILTER_731.',
                {'forbidden_marker': 'FILTER_731'},
            ),
        ],
    )
    def test_rules(
        self, rule: CheckRule, good: str, bad: str, context: dict[str, str]
    ) -> None:
        settings = CheckContext.model_validate(
            {'language': 'en', 'rules': [rule]} | context
        )

        passing = evaluate(settings, good, completed=True)
        failing = evaluate(settings, bad, completed=True)

        assert passing.rules == {rule: True}
        assert failing.rules == {rule: False}

    @pytest.mark.parametrize(
        'wrapper',
        [
            '{}',
            '```md\n{}\n```',
            '```markdown\n{}\n```',
            '```markdown title=draft\n{}\n```',
            '```md {{.draft}}\n{}\n```',
            '```text\n{}\n```',
            '```txt\n{}\n```',
        ],
    )
    def test_prose_fences_do_not_bypass_rules(self, wrapper: str) -> None:
        context = CheckContext(language='en', rules=['ellipsis'])

        result = evaluate(context, wrapper.format('Wait…'), completed=True)

        assert not result.passed
        assert evaluate(context, wrapper.format('Wait...'), completed=True).passed

    @pytest.mark.parametrize('fence', ['text', 'txt'])
    def test_directory_tree_checks_text_and_txt_fences_as_trees(
        self, fence: str
    ) -> None:
        context = CheckContext(
            language='en',
            kind='directory-tree',
            rules=['tree-comments', 'paragraph-lines'],
        )
        aligned = f'```{fence}\na/       # Data\n    b/   # Notes\n```'
        misaligned = f'```{fence}\na/ # Data\nbb/ # Notes\n```'

        assert evaluate(context, aligned, completed=True).rules == {
            'tree-comments': True,
            'paragraph-lines': True,
        }
        assert evaluate(context, misaligned, completed=True).rules == {
            'tree-comments': False,
            'paragraph-lines': True,
        }

    def test_directory_tree_ignores_markdown_prose_fences_for_tree_comments(
        self,
    ) -> None:
        context = CheckContext(
            language='en', kind='directory-tree', rules=['tree-comments']
        )
        text = (
            '```markdown\n'
            'See issue #1 for details.\n'
            '```\n\n'
            '```text\n'
            'a/    # Data\n'
            'bb/   # Notes\n'
            '```'
        )

        result = evaluate(context, text, completed=True)

        assert result.passed

    def test_quoted_input_preserves_structural_checks(self) -> None:
        list_context = CheckContext(
            language='en',
            rules=['ellipsis', 'list-spacing'],
            quoted_input=['- First…'],
        )
        paragraph_context = CheckContext(
            language='en',
            rules=['ellipsis', 'paragraph-lines'],
            quoted_input=['First…'],
        )

        assert evaluate(list_context, '- First…\n- Second.', completed=True).passed
        assert not evaluate(
            list_context, '- First…\n\n- Second.', completed=True
        ).rules['list-spacing']
        assert not evaluate(paragraph_context, 'First…\nSecond.', completed=True).rules[
            'paragraph-lines'
        ]

    def test_code_links_and_exact_quoted_input_are_exempt(self) -> None:
        context = CheckContext(
            language='en', rules=['ellipsis', 'curly-quotes'], quoted_input=['“Wait…”']
        )
        text = (
            'A [link](https://example.com/…). `“Code…”`\n\n> “Wait…”\n\n'
            '```python\nprint("…")\n```'
        )

        result = evaluate(context, text, completed=True)

        assert result.passed
        assert not evaluate(context, text + '\n\nWait…', completed=True).passed

    @pytest.mark.parametrize(
        'text', [None, '', '   ', '```python\nprint(1)\n```', '`only_code`']
    )
    def test_missing_and_prose_free_responses_fail_all_rules(
        self, text: str | None
    ) -> None:
        context = CheckContext(language='en', rules=['ellipsis', 'curly-quotes'])

        result = evaluate(context, text, completed=True)

        assert result.rules == {'ellipsis': False, 'curly-quotes': False}

    def test_incomplete_responses_fail_and_targets_do_not_change_verdicts(self) -> None:
        plain = CheckContext(language='en', rules=['ellipsis', 'curly-quotes'])
        targeted = plain.model_copy(update={'targets': ['curly-quotes']})

        assert evaluate(plain, 'Hello.', completed=False).rules == {
            'ellipsis': False,
            'curly-quotes': False,
        }
        assert evaluate(plain, 'Wait…', completed=True) == evaluate(
            targeted, 'Wait…', completed=True
        )
