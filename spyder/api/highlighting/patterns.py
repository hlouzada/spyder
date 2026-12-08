# -*- coding: utf-8 -*-
#
# Copyright © Spyder Project Contributors
# Licensed under the terms of the MIT License
# (see spyder/__init__.py for details)

"""Patterns of the links that editors underline and open."""

# Standard library imports
import re

# Local imports
from spyder.utils.qstringhelpers import qstring_length


DEFAULT_PATTERNS = {
    'file':
        r'file:///?(?:[\S]*)',
    'issue':
        (r'(?:(?:(?:gh:)|(?:gl:)|(?:bb:))?[\w\-_]*/[\w\-_]*#\d+)|'
         r'(?:(?:(?:gh-)|(?:gl-)|(?:bb-))\d+)'),
    'mail':
        r'(?:mailto:\s*)?([a-z0-9_\.-]+)@([\da-z\.-]+)\.([a-z\.]{2,6})',
    'url':
        r"https?://([\da-z\.-]+)\.([a-z\.]{2,6})([/\w\.-]*)[^ ^'^\"]+",
}


def get_span(match, key=None):
    """Span of a match in UTF-16 code units, as ``QString`` counts them."""
    if key is not None:
        start, end = match.span(key)
    else:
        start, end = match.span()
    start16 = qstring_length(match.string[:start])
    end16 = start16 + qstring_length(match.string[start:end])
    return start16, end16


def create_patterns(patterns, compile=False):
    """
    Create patterns from pattern dictionary.

    The key correspond to the group name and the values a list of
    possible pattern alternatives.
    """
    regex = '|'.join(
        "(?P<%s>%s)" % (key, value) for key, value in patterns.items()
    )

    if compile:
        regex = re.compile(regex)

    return regex


DEFAULT_PATTERNS_TEXT = create_patterns(DEFAULT_PATTERNS, compile=False)
DEFAULT_COMPILED_PATTERNS = re.compile(DEFAULT_PATTERNS_TEXT)
