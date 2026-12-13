"""Pytest plugin that reports what the main thread does while a test hangs."""

import collections
import os
import threading
import time
import traceback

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

    import pytestqt.wait_signal as ws
    from pytestqt.qt_compat import qt_api

    count(ws.MultiSignalBlocker, "_quit_loop_by_timeout")
    original_exec = qt_api.exec

    def exec_(obj, *args, **kwargs):
        counts["qt_api.exec:enter"] += 1
        try:
            return original_exec(obj, *args, **kwargs)
        finally:
            counts["qt_api.exec:return"] += 1

    qt_api.exec = exec_

    from qtpy.QtCore import QEvent, QObject
    from qtpy.QtWidgets import QApplication

    current = {}
    original_wait = ws.MultiSignalBlocker.wait

    def wait(self):
        current["blocker"] = self
        return original_wait(self)

    ws.MultiSignalBlocker.wait = wait

    class Watcher(QObject):
        last_check = 0.0

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Timer:
                counts[f"Timer->{type(obj).__name__}"] += 1
            now = time.time()
            after_quit = current.get("after_quit")
            if after_quit and now - after_quit["t"] < 0.1 and len(after_quit["events"]) < 40:
                after_quit["events"].append(
                    f"{now:.3f} event {event.type()} -> {type(obj).__name__}: {short_stack()}"
                )
            if now - self.last_check > 0.5:
                self.last_check = now
                blocker = current.get("blocker")
                app = QApplication.instance()
                timer = getattr(blocker, "_timer", None)
                last["state"] = (
                    f"timer active={timer.isActive() if timer else None} "
                    f"remaining={timer.remainingTime() if timer else None} "
                    f"id={timer.timerId() if timer else None} "
                    f"loop_running={blocker._loop.isRunning() if blocker else None} "
                    f"app_state={app.applicationState()} "
                    f"active={type(app.activeWindow()).__name__} "
                    f"popup={type(app.activePopupWidget()).__name__} "
                    f"modal={type(app.activeModalWidget()).__name__}"
                )
            return False

    def install_watcher():
        app = QApplication.instance()
        watcher = Watcher(app)
        app.installEventFilter(watcher)
        current["watcher"] = watcher

    original_start = qt_api.exec

    def exec_watching(obj, *args, **kwargs):
        if "watcher" not in current and QApplication.instance() is not None:
            install_watcher()
        return original_start(obj, *args, **kwargs)

    qt_api.exec = exec_watching

    from qtpy.QtCore import QCoreApplication, QEventLoop

    nested = []

    def short_stack():
        frames = traceback.extract_stack()[:-2]
        return " <- ".join(
            f"{os.path.basename(f.filename)}:{f.lineno}:{f.name}"
            for f in reversed(frames[-14:])
        )

    def wrap_static(owner, name):
        original = getattr(owner, name)

        def wrapper(*args, **kwargs):
            counts[f"{owner.__name__}.{name}"] += 1
            nested.append(f"{time.time():.3f} {owner.__name__}.{name}: {short_stack()}")
            return original(*args, **kwargs)

        setattr(owner, name, staticmethod(wrapper))

    for owner, name in [
        (QCoreApplication, "processEvents"),
        (QApplication, "processEvents"),
        (QCoreApplication, "sendPostedEvents"),
        (QApplication, "sendPostedEvents"),
    ]:
        wrap_static(owner, name)

    original_loop_pe = QEventLoop.processEvents

    def loop_pe(self, *args, **kwargs):
        counts["QEventLoop.processEvents"] += 1
        nested.append(f"{time.time():.3f} QEventLoop.processEvents: {short_stack()}")
        return original_loop_pe(self, *args, **kwargs)

    QEventLoop.processEvents = loop_pe

    after_quit = {"t": 0.0, "events": []}
    original_quit = ws.MultiSignalBlocker._quit_loop_by_timeout

    def quit_(self):
        after_quit["t"] = time.time()
        after_quit["events"] = [f"{time.time():.3f} quit: {short_stack()}"]
        return original_quit(self)

    ws.MultiSignalBlocker._quit_loop_by_timeout = quit_
    current["after_quit"] = after_quit

    def dump_details():
        time.sleep(float(os.environ.get("HANG_DETAILS_AFTER", "60")))
        with open(os.environ.get("HANG_PROBE_LOG", "hang_probe.log") + ".details", "w") as out:
            print("== nested processEvents-like calls (last 30)", file=out)
            for line in nested[-30:]:
                print(line, file=out)
            print("== events within 100 ms after the last quit", file=out)
            for line in after_quit["events"]:
                print(line, file=out)

    threading.Thread(target=dump_details, daemon=True).start()

    variant = os.environ.get("HANG_VARIANT", "none")
    if variant == "no_calltip":
        CallTipWidget.show_tip = lambda self, *args, **kwargs: None
    elif variant == "no_fill":
        SnippetsExtension._fill_call_arguments = lambda self, response: None
    counts[f"variant:{variant}"] += 1

    threading.Thread(target=report, daemon=True).start()
