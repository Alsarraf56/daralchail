"""Gunicorn settings, loaded automatically from the project root.

The background worker (imports, unpaid-order and reservation expiry, payment reconciliation, retries, outbox) must
run somewhere. On the single Render web service there is no separate worker service, so the gunicorn master starts
`manage.py run_worker` next to the web workers and restarts it if it stops. Set RUN_INPROCESS_WORKER=0 when a
dedicated worker service (or cron) runs it instead. Every worker task is idempotent and uses row locks, so a second
worker is safe.
"""
import os
import subprocess
import sys
import threading
import time

_proc = {"p": None, "stop": False}


def _supervise(log):
    while not _proc["stop"]:
        p = subprocess.Popen([sys.executable, "manage.py", "run_worker"], cwd=os.path.dirname(os.path.abspath(__file__)))
        _proc["p"] = p
        log.info("background worker started (pid %s)", p.pid)
        p.wait()
        if not _proc["stop"]:
            log.warning("background worker exited with %s; restarting in 10s", p.returncode)
            time.sleep(10)


def when_ready(server):
    if os.environ.get("RUN_INPROCESS_WORKER", "1") != "0":
        threading.Thread(target=_supervise, args=(server.log,), daemon=True).start()


def on_exit(server):
    _proc["stop"] = True
    if _proc["p"] and _proc["p"].poll() is None:
        _proc["p"].terminate()
