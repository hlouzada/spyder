# -*- coding: utf-8 -*-
#
# Copyright © Spyder Project Contributors
# Licensed under the terms of the MIT License
# (see spyder/__init__.py for details)

"""Tests for session.py."""

# Standard library imports
import random
import re
import threading
import time

# Third party imports
import pytest

# Local imports
from spyder.api.highlighting.session import (
    BLANK,
    IPYTHON,
    LINK,
    SyntaxSession,
    flag_tokens,
    overlay,
)
from spyder.api.highlighting.tokens import TokenKind as K


TIMEOUT = 10
URL = re.compile(r"https?://\S+")


def tokens(session, start_line, end_line):
    return session.request_tokens(start_line, end_line).result(TIMEOUT)


def test_tokens_are_computed_off_the_calling_thread():
    session = SyntaxSession("python", "x = 1\n")
    names = []
    session.request_tokens(0, 1).add_done_callback(
        lambda _: names.append(threading.current_thread().name)
    )
    answer = tokens(session, 0, 1)

    assert answer.lines == [[(2, 1, K.OPERATOR, 0), (4, 1, K.NUMBER, 0)]]
    assert names and names[0].startswith("spyder-syntax")


def test_request_sees_the_edits_sent_before_it():
    session = SyntaxSession("python", "x = 1\n")

    session.edit([(0, 4, 1, "'a'"), (1, 0, 0, "# c\n")], version=1)
    answer = tokens(session, 0, 3)

    assert answer.version == 1
    assert answer.start_line == 0
    assert answer.lines == [
        [(2, 1, K.OPERATOR, 0), (4, 3, K.STRING, 0)],
        [(0, 3, K.COMMENT, 0)],
        [],
    ]

    session.set_text("y = 2", version=2)
    answer = tokens(session, 0, 9)
    assert answer.version == 2
    assert answer.lines == [[(2, 1, K.OPERATOR, 0), (4, 1, K.NUMBER, 0)]]


def test_answer_carries_a_snapshot_of_the_whole_text():
    session = SyntaxSession("python", "x = 1\ny = 'a'\n")
    answer = tokens(session, 0, 1)

    assert answer.snapshot.line_count == 3
    assert answer.snapshot.get_kind_at(1, 5) == K.STRING


def test_text_without_grammar_has_no_tokens():
    session = SyntaxSession("no-such-language", "x = 1\n\ty\n")
    answer = tokens(session, 0, 5)

    assert answer.snapshot is None
    assert answer.lines == [[], [], []]

    session.set_extras(blanks=True)
    session.edit([(1, 1, 1, "a b")], version=1)
    answer = tokens(session, 1, 2)
    assert answer.lines == [[(0, 1, K.NORMAL, BLANK), (2, 1, K.NORMAL, BLANK)]]


def test_blanks_and_links_are_flagged():
    session = SyntaxSession("python", "x = 'a b'  # see http://x.org now\n")
    session.set_extras(blanks=True, patterns=URL)
    (line,) = tokens(session, 0, 1).lines

    assert line == [
        (1, 1, K.NORMAL, BLANK),
        (2, 1, K.OPERATOR, 0),
        (3, 1, K.NORMAL, BLANK),
        (4, 2, K.STRING, 0),
        (6, 1, K.STRING, BLANK),
        (7, 2, K.STRING, 0),
        (9, 2, K.NORMAL, BLANK),
        (11, 1, K.COMMENT, 0),
        (12, 1, K.COMMENT, BLANK),
        (13, 3, K.COMMENT, 0),
        (16, 1, K.COMMENT, BLANK),
        (17, 12, K.COMMENT, LINK),
        (29, 1, K.COMMENT, BLANK),
        (30, 3, K.COMMENT, 0),
    ]


def test_flag_columns_are_utf16_code_units():
    # The emoji takes two UTF-16 code units.
    assert flag_tokens("😀 http://x.org", [], True, URL) == [
        (2, 1, K.NORMAL, BLANK),
        (3, 12, K.NORMAL, LINK),
    ]


def test_failed_edit_makes_token_requests_raise():
    session = SyntaxSession("python", "x = 1\n")
    session.edit([(9, 0, 0, "y")], version=1)

    with pytest.raises(ValueError, match="Line 9 is outside the document"):
        tokens(session, 0, 1)


def test_requests_and_edits_run_in_the_order_they_were_made():
    session = SyntaxSession("python", "x = 1\n")
    session.edit([(0, 4, 1, "22")], version=1)
    first = session.request_tokens(0, 1)
    session.edit([(0, 0, 0, "# ")], version=2)

    assert first.result(TIMEOUT).version == 1
    answer = tokens(session, 0, 1)
    assert answer.version == 2
    assert answer.line_count == 2
    assert answer.lines == [[(0, 8, K.COMMENT, 0)]]


def test_closed_session_fails_requests():
    session = SyntaxSession("python", "x = 1\n")
    session.close()

    with pytest.raises(RuntimeError, match="session is closed"):
        tokens(session, 0, 1)


def test_extras_change_the_flags_of_lines_seen_before():
    session = SyntaxSession("python", "x  = 1\n")
    plain = [(3, 1, K.OPERATOR, 0), (5, 1, K.NUMBER, 0)]
    assert tokens(session, 0, 1).lines == [plain]

    session.set_extras(blanks=True)
    assert tokens(session, 0, 1).lines == [
        [
            (1, 2, K.NORMAL, BLANK),
            (3, 1, K.OPERATOR, 0),
            (4, 1, K.NORMAL, BLANK),
            (5, 1, K.NUMBER, 0),
        ]
    ]
    session.set_extras()
    assert tokens(session, 0, 1).lines == [plain]


@pytest.mark.parametrize("language", ["python", "no-such-language"])
def test_edits_by_code_unit_count(language):
    session = SyntaxSession(language, "a😀b\ncd\n")
    session.set_extras(blanks=True)

    # Removes the emoji, "b", the line break and "c".
    session.edit([(0, 1, 5, " ")], version=1)
    answer = tokens(session, 0, 5)
    assert answer.line_count == 2
    assert answer.lines == [[(1, 1, K.NORMAL, BLANK)], []]

    session.edit([(0, 0, 99, "")], version=2)
    with pytest.raises(ValueError, match="removes"):
        tokens(session, 0, 1)


def test_ipython_magics():
    session = SyntaxSession(IPYTHON, "%matplotlib inline\nx = 1\n  !ls -l\n")
    answer = tokens(session, 0, 3)

    assert answer.lines[0][0] == (0, 11, K.MAGIC, 0)
    assert answer.lines[1] == [(2, 1, K.OPERATOR, 0), (4, 1, K.NUMBER, 0)]
    assert answer.lines[2][0] == (2, 3, K.MAGIC, 0)


def test_overlay():
    line = [(0, 3, K.STRING), (5, 2, K.NUMBER), (9, 1, K.OPERATOR)]

    assert overlay(line, 2, 4, K.MAGIC) == [
        (0, 2, K.STRING),
        (2, 4, K.MAGIC),
        (6, 1, K.NUMBER),
        (9, 1, K.OPERATOR),
    ]
    assert overlay(line, 7, 1, K.TYPE) == [
        (0, 3, K.STRING),
        (5, 2, K.NUMBER),
        (7, 1, K.TYPE),
        (9, 1, K.OPERATOR),
    ]
    assert overlay(line, 20, 2, K.TYPE)[-1] == (20, 2, K.TYPE)
    assert overlay([], 1, 2, K.TYPE) == [(1, 2, K.TYPE)]
    assert overlay(line, 1, 5, K.NORMAL) == [
        (0, 1, K.STRING),
        (6, 1, K.NUMBER),
        (9, 1, K.OPERATOR),
    ]


def test_calls_wait_for_the_ones_made_before_them(monkeypatch):
    open_session = SyntaxSession._open

    def slow_open(self, text):
        time.sleep(0.05)
        open_session(self, text)

    monkeypatch.setattr(SyntaxSession, "_open", slow_open)
    session = SyntaxSession("python", "")
    session.set_text("x = 1\n", version=1)
    session.edit([(0, 4, 1, "'a'")], version=2)
    answer = tokens(session, 0, 1)
    assert answer.version == 2
    assert answer.line_count == 2
    assert answer.lines == [[(2, 1, K.OPERATOR, 0), (4, 3, K.STRING, 0)]]


def test_lines_that_an_edit_left_alone_are_not_computed_again():
    session = SyntaxSession("python", "a = 1\nb = 2\nc = 3\n")
    first = tokens(session, 0, 3)

    session.edit([(1, 4, 1, "'x'")], version=1)
    second = tokens(session, 0, 3)
    assert second.lines[1] == [(2, 1, K.OPERATOR, 0), (4, 3, K.STRING, 0)]
    assert second.lines[0] is first.lines[0]
    assert second.lines[2] is first.lines[2]

    # The lines after a new line break move with their text.
    session.edit([(0, 5, 0, "\n")], version=2)
    third = tokens(session, 0, 4)
    assert third.lines[1] == []
    assert third.lines[2] is second.lines[1]
    assert third.lines[3] is second.lines[2]

    session.edit([(0, 5, 1, "")], version=3)
    assert tokens(session, 0, 3).lines == second.lines


def test_edit_changes_the_tokens_of_lines_it_did_not_replace():
    session = SyntaxSession("python", "x = 1\ny = 2\nz = 3\n")
    plain = tokens(session, 0, 3).lines

    session.edit([(0, 4, 0, '"""')], version=1)
    assert tokens(session, 1, 3).lines == [
        [(0, 5, K.STRING, 0)],
        [(0, 5, K.STRING, 0)],
    ]

    session.edit([(0, 4, 3, "")], version=2)
    assert tokens(session, 0, 3).lines == plain


def test_semantic_tokens_change_lines_that_were_computed():
    session = SyntaxSession("python", "x = 1\ny = 2\n")
    plain = tokens(session, 0, 2).lines

    # One token of the first type of the legend on "y".
    session.set_semantic_tokens(0, [1, 0, 1, 0, 0])
    colored = tokens(session, 0, 2).lines
    assert colored[0] == plain[0]
    assert colored[1][0][:2] == (0, 1)
    assert colored[1][1:] == plain[1]

    session.set_semantic_tokens(0, None)
    assert tokens(session, 0, 2).lines == plain


@pytest.mark.parametrize("language", ["python", IPYTHON, "no-such-language"])
@pytest.mark.parametrize("seed", range(4))
def test_answers_after_edits_match_a_new_session(language, seed):
    rng = random.Random(seed)
    text = (
        "%timeit f(1)\n"
        "import os\n"
        "\n"
        "class Foo(Base):\n"
        '    """Doc é, see http://x.org."""\n'
        "\n"
        "    def meth(self, x=1):\n"
        "        s = f'{x!r} 😀'  # c\n"
        "        return [s, os.sep]\n"
        "\n"
        "value = Foo().meth(\n"
        "    2,\n"
        ")\n"
    ) * 3
    pieces = [
        "", "x", "\n", '"""', "'", "# ", "(", ")", " = 1", "é", "😀", "\\",
        "  ", "!ls", "def f(a):\n    return a\n", "http://y.org ",
    ]
    session = SyntaxSession(language, text)
    session.set_extras(blanks=True, patterns=URL)

    for version in range(1, 150):
        edits = []
        for _ in range(rng.choice([1, 1, 1, 3])):
            start = rng.randrange(len(text) + 1)
            end = min(len(text), start + rng.choice([0, 0, 0, 1, 2, 9, 50]))
            # An editor never splits a surrogate pair.
            if "\ud800" <= text[start - 1 : start] <= "\udbff":
                start -= 1
            inserted = rng.choice(pieces)
            line = text.count("\n", 0, start)
            character = text[text.rfind("\n", 0, start) + 1 : start]
            edits.append(
                (
                    line,
                    len(character.encode("utf-16-le")) // 2,
                    len(text[start:end].encode("utf-16-le")) // 2,
                    inserted,
                )
            )
            text = text[:start] + inserted + text[end:]

        session.edit(edits, version)
        line_count = text.count("\n") + 1
        first = rng.randrange(line_count)
        last = first + rng.choice([1, 5, line_count])
        answer = tokens(session, first, last)

        new = SyntaxSession(language, text)
        new.set_extras(blanks=True, patterns=URL)
        expected = tokens(new, first, last)
        assert answer.line_count == expected.line_count == line_count
        assert answer.lines == expected.lines


def test_many_sessions_keep_their_own_order():
    sessions = [SyntaxSession("python", "") for _ in range(12)]
    for version in range(1, 60):
        for index, session in enumerate(sessions):
            session.edit([(0, 0, 0, f"{index}")], version)

    for index, session in enumerate(sessions):
        answer = session.request_tokens(0, 1).result(TIMEOUT)
        assert answer.version == 59
        assert answer.lines == [[(0, 59 * len(str(index)), K.NUMBER, 0)]]


def test_a_busy_session_does_not_hold_up_another_one():
    release = threading.Event()
    busy = SyntaxSession("python", "x = 1\n")
    busy._queue_call(release.wait)
    waiting = busy.request_tokens(0, 1)
    try:
        other = SyntaxSession("python", "y = 2\n")
        assert tokens(other, 0, 1).line_count == 2
        assert not waiting.done()
    finally:
        release.set()

    assert waiting.result(TIMEOUT).line_count == 2
