"""restart.py
Tiny standalone relauncher for app.py. The SETTINGS tab spawns this as its own detached process, then app.py exits - so the old window is fully gone before the fresh one comes up."""

import os
import subprocess
import sys
import time

from core.app_paths import base_dir

HERE = base_dir()
# Frozen build: relaunch the .exe itself (sys.executable *is* the app, there
# is no separate app.py to hand to a Python interpreter). Running from
# source: fall back to the old "python app.py" behaviour.
FROZEN = getattr(sys, "frozen", False)
APP = sys.executable if FROZEN else os.path.join(HERE, "app.py")


def _wait_for_exit(pid, timeout=5.0):
    """Poll until the given PID is gone, or timeout seconds elapse."""
    if pid <= 0:
        return
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            return  # parent gone
        time.sleep(0.05)


def main():
    """Main."""
    parent_pid = 0
    if len(sys.argv) > 1:
        try:
            parent_pid = int(sys.argv[1])
        except ValueError:
            parent_pid = 0

    _wait_for_exit(parent_pid)

    # Launch a fresh instance and let this helper exit. Detached so it doesn't
    # stay tied to this short-lived launcher process. Frozen: APP already *is*
    # the exe, so just run it directly rather than handing it to itself as an
    cmd = [APP] if FROZEN else [sys.executable, APP]
    subprocess.Popen(cmd, cwd=HERE)


if __name__ == "__main__":
    main()
