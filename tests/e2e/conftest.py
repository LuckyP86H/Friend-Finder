"""Runs the real app: a Python Worker under `pywrangler dev` with a throwaway local D1."""

import os
import signal
import subprocess
import tempfile
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[2]
PORT = 8799
# Local servers must not go through any HTTP proxy the machine has configured.
ENV = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy")}


@pytest.fixture(scope="session")
def base_url() -> Iterator[str]:
    url = f"http://localhost:{PORT}"
    with tempfile.TemporaryDirectory() as state:
        subprocess.run(
            [
                "npx",
                "wrangler",
                "d1",
                "migrations",
                "apply",
                "DB",
                "--local",
                "--persist-to",
                state,
            ],
            cwd=ROOT,
            env=ENV | {"CI": "1"},
            check=True,
            capture_output=True,
        )
        log = Path(state) / "server.log"
        with log.open("w") as output:
            server = subprocess.Popen(
                ["uv", "run", "pywrangler", "dev", "--port", str(PORT), "--persist-to", state],
                cwd=ROOT,
                env=ENV,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            for _ in range(180):
                try:
                    opener.open(f"{url}/api/survey", timeout=2)
                    break
                except OSError:
                    assert server.poll() is None, log.read_text()[-3000:]
                    time.sleep(1)
            else:
                pytest.fail(log.read_text()[-3000:])
            yield url
        finally:
            os.killpg(server.pid, signal.SIGTERM)
            server.wait(timeout=30)
            text = log.read_text()
            if " 500 " in text or "Traceback" in text:
                print(text[-6000:])


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict[str, Any]) -> dict[str, Any]:
    path = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
    return browser_type_launch_args | ({"executable_path": path} if path else {})
