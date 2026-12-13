"""Pytest plugin that reports what the main thread does while a test hangs."""

import collections
import os
import threading
import time

counts = collections.Counter()
last = {}


def count(cls, name):
    original = getattr(cls, name)

    def wrapper(self, *args, **kwargs):
        key = f"{cls.__name__}.{name}"
        if args and hasattr(args[0], "type") and callable(args[0].type):
            counts[f"{key}:{args[0].type()}"] += 1
        else:
            counts[key] += 1
            if args:
                last[key] = repr(args[0])[:80]
        return original(self, *args, **kwargs)

    setattr(cls, name, wrapper)


def report():
    start = time.time()
    previous = collections.Counter()
    out = open(os.environ.get("HANG_PROBE_LOG", "hang_probe.log"), "w")
    while True:
        time.sleep(2)
        delta = counts - previous
        previous = counts.copy()
        print(
            f"[probe {time.time() - start:6.1f}s] {dict(delta)} last={last}",
            file=out,
            flush=True,
        )


def pytest_configure(config):
    from spyder.plugins.editor.extensions.snippets import SnippetsExtension
    from spyder.plugins.editor.widgets.codeeditor import CodeEditor
    from spyder.widgets.calltip import CallTipWidget

    count(CodeEditor, "inputMethodQuery")
    count(CodeEditor, "paintEvent")
    count(CodeEditor, "event")
    count(CodeEditor, "process_signatures")
    count(CodeEditor, "request_signature")
    count(CodeEditor, "show_calltip")
    count(SnippetsExtension, "_fill_call_arguments")
    count(SnippetsExtension, "insert_snippet")
    count(SnippetsExtension, "select_snippet")
    count(CallTipWidget, "show_tip")
    count(CallTipWidget, "eventFilter")

    threading.Thread(target=report, daemon=True).start()
