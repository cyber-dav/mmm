"""Uses the open application as a person would, to check it on another computer."""

import json
import sys
import time
import urllib.request
from typing import Any

BASE = "http://localhost:8420"


def call(method: str, path: str, body: Any = None) -> Any:
    """Send a request like the ones of the page."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(BASE + path, data, {"X-MMM": "1"}, method=method)
    with urllib.request.urlopen(request, timeout=120) as answer:
        text = answer.read().decode("utf-8")
    return json.loads(text) if path.startswith("/api") and "report" not in path else text


def main() -> None:
    """Create the invented shop, calculate it quickly and open the report."""
    for _ in range(900):
        try:
            call("GET", "/")
            break
        except OSError:
            time.sleep(1)
    client = call("POST", "/api/demo")["form"]["client"]
    path = f"/api/clients/{client}"
    assert call("POST", f"{path}/check")["ok"]
    started = time.time()
    call("POST", f"{path}/job", {"quick": True})
    while (state := call("GET", path))["job"]["state"] == "running":
        time.sleep(1)
    print(state["job"])
    if state["job"]["state"] != "done":
        sys.exit("El cálculo no ha terminado bien")
    print(f"Prueba rápida: {time.time() - started:.0f} s")
    report = call("GET", f"{path}/runs/{state['runs'][0]['id']}/report")
    assert "Cuánto aporta cada canal" in report
    assert call("GET", f"{path}/runs/{state['runs'][0]['id']}/budget")["blockers"]
    print("Todo correcto")


if __name__ == "__main__":
    main()
