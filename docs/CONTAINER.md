# Local container check

The container packages the browser workbench only. You can let the included container workflow run on GitHub after merging into main. It builds, starts the app and calls its health endpoint. Check the Actions tab to see the actual result. A local Docker install is optional.

From a checkout with Docker running, use the following commands.

```sh
docker build -t patchlens:local .
docker run --rm -p 127.0.0.1:8000:8000 patchlens:local
```

Stop a previous workbench on port 8000 first. Open [health](http://127.0.0.1:8000/health) and [the workbench](http://127.0.0.1:8000). Stop with Control+C. The container has its own loopback address, so use the native Python setup for local Ollama. No secrets or app keys are required. Do not expose the development workbench to the internet.
