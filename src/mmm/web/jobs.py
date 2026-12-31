"""Long calculations in a separate process, with progress anyone can read from a file."""

import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

FILE, CANCEL, LOG = "job.json", "job.cancel", "job.log"
BEAT_SECONDS = 3
# Without news for this long, the process is gone: closed window, restart or crash.
LOST_SECONDS = 60
ACTIVE = {"running"}
Job = dict[str, Any]


def write_job(folder: Path, job: Job) -> None:
    """Replace the state file in one move, so nobody reads it half written."""
    temporary = folder / f"{FILE}.{os.getpid()}.tmp"
    temporary.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    for attempt in range(20):
        try:
            temporary.replace(folder / FILE)
            return
        except PermissionError:  # Windows, while someone is reading it
            if attempt == 19:
                raise
            time.sleep(0.05)


def read_job(folder: Path) -> Job | None:
    """State of the last calculation of a client."""
    try:
        job: Job = json.loads((folder / FILE).read_text(encoding="utf-8"))
    except (FileNotFoundError, PermissionError):
        return None
    if job["state"] in ACTIVE and time.time() - job["beat"] > LOST_SECONDS:
        job |= {"state": "failed", "error": "El cálculo se interrumpió. Vuelve a lanzarlo"}
    return job


def start_job(root: Path, folder: Path, client: str, quick: bool) -> Job:
    """Launch the calculation and return its first state."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / CANCEL).unlink(missing_ok=True)
    now = time.time()
    job: Job = {
        "state": "running",
        "step": "Preparando el cálculo",
        "done": 0,
        "total": 1 if quick else 8,
        "started": now,
        "beat": now,
        "quick": quick,
        "run": None,
        "error": None,
    }
    write_job(folder, job)
    command = [sys.executable, "-m", "mmm.web.worker", str(root), client]
    with (folder / LOG).open("w", encoding="utf-8") as log:
        subprocess.Popen(
            command + (["--quick"] if quick else []),
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    return job


class Reporter:
    """Keeps the state file alive from inside the worker process."""

    def __init__(self, folder: Path, stop: Callable[[], None]) -> None:
        """Start telling that the process is alive; ``stop`` ends it if cancelled."""
        self.folder, self.stop = folder, stop
        self.job: Job = json.loads((folder / FILE).read_text(encoding="utf-8"))
        self.lock = threading.Lock()
        self.ended = threading.Event()
        self.thread = threading.Thread(target=self._beat, daemon=True)
        self.thread.start()

    def update(self, **changes: Any) -> None:
        """Change the state."""
        with self.lock:
            self.job |= {**changes, "beat": time.time()}
            write_job(self.folder, self.job)

    def finish(self, **changes: Any) -> None:
        """Write the last state."""
        self.ended.set()
        self.update(**changes)

    def _beat(self) -> None:
        while not self.ended.wait(BEAT_SECONDS):
            if (self.folder / CANCEL).exists():
                self.finish(state="cancelled")
                self.stop()
                return
            self.update()
