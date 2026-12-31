"""Process that runs a whole analysis: ``python -m mmm.web.worker <root> <client>``."""

import multiprocessing
import os
import sys
import traceback
from pathlib import Path

from mmm.web.jobs import Reporter


def _stop() -> None:
    for child in multiprocessing.active_children():
        child.terminate()
    os._exit(1)


def main(root: Path, client: str, quick: bool) -> None:
    """Fit, check and write the report, telling the progress."""
    from mmm.web.workspace import Workspace

    space = Workspace(root)
    reporter = Reporter(space.runs / client, _stop)
    try:
        # Slow to import, so the first state is already visible.
        from mmm.config import load_config
        from mmm.ingest.build import load_dataset
        from mmm.pipeline import check_run, fit_run, write_report
        from mmm.reporting.results import results

        config = load_config(space.config_path(client))
        dataset = load_dataset(space.processed / client)
        done = 0
        reporter.update(step="Calculando cuánto aporta cada canal")

        def step(label: str) -> None:
            nonlocal done
            done += 1
            reporter.update(step=label, done=done)

        run = fit_run(config, dataset, space.runs, quick)
        if not quick:
            check_run(run, step=step)
        reporter.update(step="Creando el informe", done=reporter.job["total"])
        write_report(run)
        if not quick:
            results(run)
        reporter.finish(state="done", run=run.id)
    except ValueError as error:
        traceback.print_exc()
        reporter.finish(state="failed", error=str(error))
    except Exception:
        traceback.print_exc()
        reporter.finish(
            state="failed",
            error=f"Error inesperado. El detalle está en {space.runs / client / 'job.log'}",
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], "--quick" in sys.argv)
