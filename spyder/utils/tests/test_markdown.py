# -*- coding: utf-8 -*-
#
# Copyright © Spyder Project Contributors
# Licensed under the terms of the MIT License
# (see spyder/__init__.py for details)

"""Tests for spyder.utils.markdown."""

from spyder.utils.markdown import (
    extract_docstring_from_markdown,
    extract_markdown_prose,
    markdown_to_html,
    markdown_to_plaintext,
    markdown_to_tooltip_html,
)
from spyder.utils.theme_manager import THEME_MANAGER


HOVER_MD = (
    "```python\n"
    "def foo(x: int) -> str\n"
    "```\n"
    "\n"
    "---\n"
    "\n"
    "Does **something** with `x`."
)


def test_tooltip_html_hover(qapp):
    html = markdown_to_tooltip_html(HOVER_MD)

    # Single line of HTML: the tooltip pipeline turns newlines into <br>.
    assert "\n" not in html

    # No markdown syntax left.
    assert "```" not in html
    assert "**" not in html

    # Code block is highlighted with inline styles.
    assert html.startswith("<pre ")
    assert "<span style=" in html

    # Emphasis and inline code are rendered with Qt-supported tags.
    assert "<strong>something</strong>" in html
    assert "<tt>x</tt>" in html
    assert "<code>" not in html


def test_tooltip_html_multiline_code_block(qapp):
    html = markdown_to_tooltip_html("```python\nif x:\n    y = 1\n```")

    # Line breaks and indentation inside code blocks are preserved.
    assert "<br>" in html
    assert "&nbsp;" in html


def test_code_block_uses_editor_color_scheme(qapp):
    scheme = THEME_MANAGER.get_color_scheme("spyder")
    keyword_color = scheme["keyword"][0]
    definition_color = scheme["definition"][0]

    html = markdown_to_tooltip_html("```python\ndef foo():\n    pass\n```")

    # `def` (keyword) and `foo` (definition) carry the editor scheme colors.
    assert keyword_color.lower() in html.lower()
    assert definition_color.lower() in html.lower()


def test_tooltip_html_unknown_language(qapp):
    html = markdown_to_tooltip_html("```not-a-language\nsome code\n```")
    assert "some code" in html
    assert "```" not in html


def test_tooltip_html_truncation(qapp):
    lines = ["```python"] + [f"line_{i} = {i}" for i in range(20)]
    html = markdown_to_tooltip_html("\n".join(lines), max_lines=5)

    assert "..." in html
    assert "line_4" in html
    assert "line_5" not in html

    # The fence cut open by the truncation is closed again, so the result
    # still contains exactly one well-formed code block.
    assert html.count("<pre ") == 1
    assert html.count("</pre>") == 1


def test_tooltip_html_truncation_counts_lines_of_content(qapp):
    # Fences, the thematic break and blank lines take no line of a tooltip.
    markdown = (
        "```python\ndef foo(\n    x\n)\n```\n---\n"
        "first  \n  \nsecond  \nthird  \n"
    )
    html = markdown_to_tooltip_html(markdown, max_lines=5)
    assert "first" in html and "second" in html
    assert "third" not in html
    assert "..." in html

    assert "..." not in markdown_to_tooltip_html(markdown, max_lines=6)


def test_tooltip_html_code_block_style(qapp):
    markdown = "```python\nx = 1\n```"

    # Long lines of code wrap at the width of the tooltip.
    assert "white-space:pre-wrap" in markdown_to_tooltip_html(markdown)

    # Qt gives <pre> its own font, so the font of the code is set on it.
    html = markdown_to_tooltip_html(markdown, code_font="Some Mono")
    assert html.startswith("<pre ")
    assert "font-family:'Some Mono'" in html.split(">")[0]


def test_tooltip_html_headings_keep_the_text_size(qapp):
    html = markdown_to_tooltip_html("# Title\n\nParameters\n----------\ntext")
    assert "<h1>" not in html and "<h2>" not in html
    assert "<b>Title</b>" in html
    assert "<b>Parameters</b>" in html


def test_plaintext(qapp):
    plain = markdown_to_plaintext(HOVER_MD)
    assert "def foo(x: int) -> str" in plain
    assert "Does something with x." in plain
    assert "```" not in plain
    assert "**" not in plain


def test_extract_markdown_prose():
    # A signature-only hover has no prose.
    assert extract_markdown_prose("```python\ntest()\n```\n") == ""

    # Fences, thematic breaks and escapes are removed from the prose.
    assert extract_markdown_prose(HOVER_MD) == "Does **something** with `x`."

    # pylsp escapes markdown punctuation in docstrings.
    prose = extract_markdown_prose(
        "```python\nint(x=0)\n```\n\n\nreturn x.\\_\\_int\\_\\_()."
    )
    assert prose == "return x.__int__()."


def test_extract_docstring_from_markdown():
    # What pyrefly sends for a function with a numpydoc docstring.
    markdown = (
        "```python\n(function) walk: def walk(\n    top: str\n) -> Iterator\n"
        "```\n---\n"
        "Directory tree generator.  \n  \n"
        "Parameters  \n----------  \ntop : str  \n"
        "&nbsp;&nbsp;&nbsp;&nbsp;Where to start, e.g. \\_private.  \n  \n"
        "Examples  \n--------  \n"
        "```python  \n>>> walk('a\\_b')  \n```  \n['a\\_b']  \n"
    )
    assert extract_docstring_from_markdown(markdown) == (
        "(function) walk: def walk(\n    top: str\n) -> Iterator\n\n"
        "Directory tree generator.\n\n"
        # The underline of a section is not taken for a thematic break.
        "Parameters\n----------\ntop : str\n"
        "    Where to start, e.g. _private.\n\n"
        # The doctest stays next to its output, and code keeps its
        # backslashes.
        "Examples\n--------\n>>> walk('a\\_b')\n['a_b']"
    )
    assert extract_docstring_from_markdown("plain") == "plain"


def test_html_render(qapp):
    html = markdown_to_html(HOVER_MD)

    # Standard HTML for a web view: code block structure and newlines kept.
    assert '<pre><code class="language-python">' in html
    assert "<strong>something</strong>" in html
    assert "```" not in html


def test_links(qapp):
    # Language servers link to local files.
    html = markdown_to_html("[x](file:///home/x/y.ts#L328%2C5)")
    assert '<a href="file:///home/x/y.ts#L328%2C5">x</a>' in html

    # Dangerous protocols never become anchors.
    assert "<a href=" not in markdown_to_html("[x](javascript:alert(1))")


def test_raw_html_escaped(qapp):
    # Server content must never inject markup: the Help pane is a full
    # browser engine and tooltips render rich text.
    hostile = 'before <script>alert(1)</script> <img src=x onerror=alert(1)>'
    for renderer in (markdown_to_html, markdown_to_tooltip_html):
        html = renderer(hostile)
        assert "<script" not in html
        assert "<img" not in html
        assert "&lt;script&gt;" in html
