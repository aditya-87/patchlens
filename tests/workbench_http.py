"""Run the JavaScript integration tests on a temporary loopback-only workbench."""
import os
import shutil
import socket
import subprocess
from threading import Thread

import uvicorn


def main():
    node = shutil.which("node")
    if not node:
        raise SystemExit("Install Node.js to run the workbench integration tests.")
    config = uvicorn.Config("lens.web:app", log_level="warning", ws="none")
    server = uvicorn.Server(config)
    # Keep the port reserved throughout startup, even during parallel CI runs.
    with socket.create_server(("127.0.0.1", 0)) as sock:
        port = sock.getsockname()[1]
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            # The socket queues the first connection until Uvicorn accepts it.
            result = subprocess.run(
                [node, "--test", "tests/workbench_http.cjs"],
                env={**os.environ, "PATCHLENS_TEST_PORT": str(port)}, timeout=60,
            )
        finally:
            server.should_exit = True
            worker.join(timeout=5)
        if worker.is_alive():
            raise SystemExit("The temporary workbench did not shut down.")
        raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
