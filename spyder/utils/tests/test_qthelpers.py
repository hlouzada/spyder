# -*- coding: utf-8 -*-
#
# Copyright © Spyder Project Contributors
# Licensed under the terms of the MIT License
#

"""
Tests for qthelpers.py
"""

# Standard library imports
import gc
import os
import threading

# Third party imports
import pytest
from qtpy.QtCore import QAbstractEventDispatcher, QUrl
from qtpy.QtWidgets import QApplication

# Local imports
from spyder.utils.qthelpers import (
    collect_due_generations,
    collect_garbage_in_main_thread,
    file_uri,
)


@pytest.mark.skipif(os.name != 'nt', reason="Only meaningful on Windows")
@pytest.mark.parametrize(
    "fname, host",
    [
        ("C:\\Users\\spyder\\file.txt", ""),
        ("\\\\server\\share\\dir\\file.txt", "server"),
    ]
)
def test_file_uri_windows(fname, host):
    """
    Check that file_uri gives valid URLs for local and UNC paths.

    This is a regression test for spyder-ide/spyder#26432
    """
    url = QUrl()
    url.setUrl(file_uri(fname))
    assert url.isValid()
    assert url.isLocalFile()
    assert url.host() == host
    assert os.path.normpath(url.toLocalFile()) == fname


def test_collect_garbage_in_main_thread(qtbot):
    """
    Check that cyclic garbage is collected in the main thread only.

    A worker thread that allocates past the threshold of the youngest
    generation must not run the collector.
    """
    collected_in = []

    class Cycle:
        def __init__(self):
            self.cycle = self

        def __del__(self):
            collected_in.append(threading.current_thread())

    collect_garbage_in_main_thread(QApplication.instance())
    try:
        Cycle()
        kept = []
        worker = threading.Thread(
            target=lambda: kept.extend(
                [] for _ in range(2 * gc.get_threshold()[0])
            )
        )
        worker.start()
        worker.join()
        assert collected_in == []

        qtbot.waitUntil(lambda: len(collected_in) > 0)
        assert collected_in == [threading.main_thread()]
    finally:
        QAbstractEventDispatcher.instance().aboutToBlock.disconnect(
            collect_due_generations
        )
        gc.enable()
