#!/bin/bash
# Dump the stacks of the test process when pytest_log.txt stops growing,
# then kill it so run_tests.sh moves on to its next attempt.
LIMIT=${HANG_LIMIT:-300}
PYSPY=$(command -v py-spy)
while true; do
    sleep 30
    [ -f pytest_log.txt ] || continue
    age=$(( $(date +%s) - $(stat -c %Y pytest_log.txt) ))
    [ "$age" -gt "$LIMIT" ] || continue
    echo "=== HANG: pytest_log.txt unchanged for ${age}s at $(date -u +%T)"
    tail -n 3 pytest_log.txt
    ps -eo pid,ppid,stat,etime,cmd --forest | grep -E "python|Xvfb|QtWebEngine|pyrefly|ruff" | grep -v grep | cut -c1-200
    for pid in $(pgrep -f '^python[0-9.]* runtests.py'); do
        echo "=== py-spy --native $pid"
        sudo "$PYSPY" dump --native --pid "$pid"
        echo "=== gdb $pid"
        sudo gdb -p "$pid" -batch -ex "set pagination off" -ex "info threads" \
            -ex "thread apply all bt 50" 2>&1 | grep -v "^\[New LWP"
    done
    for pid in $(pgrep -f 'spyder_kernels.console'); do
        echo "=== py-spy kernel $pid"
        sudo "$PYSPY" dump --pid "$pid" 2>&1 | head -n 80
    done
    echo "=== killing the test process"
    sudo kill -9 $(pgrep -f '^python[0-9.]* runtests.py')
    touch pytest_log.txt
done
