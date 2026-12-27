# Local container check

The container packages the browser workbench only. You can let the included container workflow run on GitHub after merging into main. It builds the image, starts the app, checks its health and runs the workbench HTTP tests from the host. The image only needs Python. Check the Actions tab to see the actual result. A local Docker install is optional.

From a checkout with Docker running, use the following commands.

```sh
docker build -t patchlens:local .
docker run --rm -p 127.0.0.1:8000:8000 patchlens:local
```

Stop a previous workbench on port 8000 first. Open [health](http://127.0.0.1:8000/health) and [the workbench](http://127.0.0.1:8000). Stop with Control+C. The container has its own loopback address, so use the native Python setup for local Ollama. No secrets or app keys are required. Do not expose the development workbench to the internet.


To test the running container, open a second terminal in the same checkout. With Node.js 24 or 26 installed on the host, run

```sh
PATCHLENS_TEST_PORT=8000 node --test tests/workbench_http.cjs
```

The tests compare the served assets with this checkout and send the bundled examples to the review API. Rebuild if the checkout has changed since the image was built. The separate command `.venv/bin/python -m tests.workbench_http` starts its own Python server and does not test a running container.
