# -*- coding: utf-8 -*-
#
# Copyright © Spyder Project Contributors
# Licensed under the terms of the MIT License
# (see spyder/__init__.py for details)

"""Markdown rendering for tooltips, calltips, hints and the Help pane."""

# Standard library imports
import functools
import html
import re

# Third party imports
from markdown_it import MarkdownIt
from qtpy.QtGui import QTextDocument

# Local imports
from spyder.api.highlighting.html import code_to_html
from spyder.utils.theme_manager import THEME_MANAGER


_PRE_BLOCK_RE = re.compile(r"<pre.*?</pre>", re.DOTALL)
_HEADING_RE = re.compile(r"<(/?)h[1-6]>")
_FENCE_MARKS = ("```", "~~~")
_RULE_RE = re.compile(r"\s*([-*_])(\s*\1){2,}\s*")
_ESCAPED_RE = re.compile(r"\\([\\`*_{}\[\]()#+.!<>~-])")

# Qt separates blocks with a whole line, which is too much for a tooltip.
_BLOCK_MARGINS = "margin-top:0;margin-bottom:6px"


def _highlight_code(code, language, _attrs):
    """Color a fenced code block with the editor color scheme."""
    if not language:
        return ""

    # markdown-it escapes the code itself when this returns no HTML.
    scheme = THEME_MANAGER.get_color_scheme("spyder")
    return code_to_html(code, language, scheme) or ""


@functools.lru_cache(maxsize=1)
def _make_parser():
    parser = (
        # html=False: the commonmark preset passes raw HTML through, and
        # server content ends up in a full browser engine (Help pane).
        MarkdownIt(
            "commonmark", {"html": False, "highlight": _highlight_code}
        )
        .enable("table")
        .enable("strikethrough")
    )

    # markdown-it drops file: links by default, but language servers use
    # them to point to local sources (e.g. the file that defines a type).
    default_validate = parser.validateLink
    parser.validateLink = (
        lambda url: url.startswith("file://") or default_validate(url)
    )
    return parser


def _truncate_markdown(text, max_lines):
    """
    Cut markdown source to `max_lines` lines of content, keeping fences
    balanced.

    Blank lines, code fences and thematic breaks are not content: they take
    no line of the rendered text.
    """
    kept = []
    count = 0
    fence = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(_FENCE_MARKS):
            fence = None if fence else stripped[:3]
        elif stripped and not _RULE_RE.fullmatch(line):
            if count == max_lines:
                break
            count += 1
        kept.append(line)
    else:
        return text

    if fence:
        kept.append(fence)
    kept.extend(["", "..."])
    return "\n".join(kept)


def _pre_block_to_qt(block, code_font):
    """Turn one rendered ``<pre>`` block into a single line of Qt-safe HTML."""
    # Unwrap the <code> element nested inside <pre>: Qt's rich text engine
    # doesn't support <code>.
    block = re.sub(r"(<pre[^>]*>)\s*<code[^>]*>", r"\1", block, count=1)
    block = re.sub(r"</code>\s*(</pre>)$", r"\1", block)

    match = re.match(r"(?s)^(<pre[^>]*>)(.*)(</pre>)$", block)
    if match is None:
        return block.replace("\n", "<br>")
    head, inner, tail = match.groups()

    inner = inner.strip("\n")
    inner = re.sub(
        r"(?m)^( +)", lambda m: "&nbsp;" * len(m.group(1)), inner
    )
    inner = inner.replace("\n", "<br>")

    # Long lines wrap instead of being cut at the width of the tooltip. Qt
    # gives <pre> its own font family, whatever the enclosing element sets.
    style = f"{_BLOCK_MARGINS};white-space:pre-wrap"
    if code_font:
        style += f";font-family:'{code_font}'"
    head = re.sub(r"^<pre", f'<pre style="{style}"', head)
    return head + inner + tail


def _make_qt_safe_html(rendered, code_font):
    """
    Normalize rendered markdown into a single line of HTML that survives the
    tooltip pipeline, which treats any remaining newline as a line break.
    """
    # Outside code blocks a newline is either a soft line break inside a
    # paragraph or formatting between block tags; a space renders correctly
    # for both.
    parts = []
    last = 0
    for match in _PRE_BLOCK_RE.finditer(rendered):
        parts.append(rendered[last:match.start()].replace("\n", " "))
        parts.append(_pre_block_to_qt(match.group(0), code_font))
        last = match.end()
    parts.append(rendered[last:].replace("\n", " "))
    result = "".join(parts).strip()

    # Inline code: Qt renders <tt>, not <code>.
    result = result.replace("<code>", "<tt>").replace("</code>", "</tt>")

    # Qt draws the cells of a table without any space between them.
    result = result.replace("<table>", '<table cellpadding="3">')

    # Qt enlarges headings, which is out of proportion in a tooltip.
    result = _HEADING_RE.sub(
        lambda match: "</b></p>" if match.group(1) else "<p><b>", result
    )
    return result.replace("<p>", f'<p style="{_BLOCK_MARGINS}">')


def markdown_to_tooltip_html(text, max_lines=None, code_font=None):
    """
    Render markdown to HTML suitable for Spyder's tooltip/calltip widgets.

    The result contains no newline characters and only tags Qt's rich text
    engine understands, so it can be embedded directly in the tooltip
    templates. If `max_lines` is given, the markdown source is truncated to
    that many lines of content (with an ellipsis) before rendering.
    `code_font` is the font family of code blocks.
    """
    if max_lines:
        text = _truncate_markdown(text, max_lines)
    return _make_qt_safe_html(_make_parser().render(text), code_font)


def extract_markdown_prose(text):
    """
    Prose part of a markdown document: fenced code blocks and thematic
    breaks removed, backslash escapes undone.

    An empty result means the document only carries code (e.g. a
    signature-only hover).
    """
    prose = re.sub(r"```.*?(```|\Z)", "", text, flags=re.DOTALL)
    prose = re.sub(r"(?m)^\s*([-*_])(\s*\1){2,}\s*$", "", prose)
    prose = _ESCAPED_RE.sub(r"\1", prose)
    return prose.strip()


def extract_docstring_from_markdown(text):
    """
    Plain text of a docstring that a language server wrapped in markdown.

    Servers such as pyrefly send the signature in a code block, a thematic
    break and the docstring, which they escape and break line by line but
    otherwise leave as written. The result is the signature, a blank line
    and the docstring with its own markup (e.g. reST) intact.
    """
    lines = []
    in_fence = False
    after_fence = False
    for line in text.split("\n"):
        if line.strip().startswith(_FENCE_MARKS):
            in_fence = not in_fence
            after_fence = not in_fence
            continue

        if after_fence and _RULE_RE.fullmatch(line):
            line = ""
        elif in_fence:
            line = line.rstrip()
        else:
            line = html.unescape(line.rstrip()).replace("\xa0", " ")
            line = _ESCAPED_RE.sub(r"\1", line)

        after_fence = False
        lines.append(line)

    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def markdown_to_html(text):
    """
    Render markdown to HTML for a full-fledged web view.

    Unlike `markdown_to_tooltip_html`, the result is standard HTML: code
    blocks keep their ``<pre><code>`` structure (with inline styles) and
    newlines are preserved.
    """
    return _make_parser().render(text)


def markdown_to_plaintext(text):
    """Extract the plain text of a markdown document."""
    document = QTextDocument()
    document.setHtml(markdown_to_tooltip_html(text))
    return document.toPlainText()
