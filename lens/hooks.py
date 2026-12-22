"""A separate signed receiver. Start only if a webhook is needed."""
import hashlib
import hmac
import json
import os
import re

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from .store import Queue


def create_app(repo, secret, queue):
    if not repo or len(secret) < 24:
        raise ValueError("Configure PATCHLENS_REPO and a long webhook secret.")
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.post("/webhooks/github", status_code=202)
    async def github(request: Request):
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 1_000_000:
                raise HTTPException(413, "Event too large")
            raw.extend(chunk)
        expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        supplied = request.headers.get("x-hub-signature-256", "")
        if not supplied.isascii() or not hmac.compare_digest(expected, supplied):
            raise HTTPException(401, "Invalid signature")
        event = request.headers.get("x-github-event")
        if event == "ping":
            return {"status": "pong"}
        if event != "pull_request":
            return {"status": "ignored"}
        delivery = request.headers.get("x-github-delivery", "")
        if not re.fullmatch(r"[a-zA-Z0-9-]{1,100}", delivery):
            raise HTTPException(400, "Invalid delivery")
        try:
            data = json.loads(raw)
            if data["action"] not in ("opened", "reopened", "synchronize", "ready_for_review"):
                return {"status": "ignored"}
            pr = data["pull_request"]
            if (data["repository"]["full_name"].lower() != repo.lower()
                    or pr.get("draft") or pr["state"] != "open"
                    or (pr["head"]["repo"] or {}).get("full_name", "").lower() != repo.lower()):
                return {"status": "ignored"}
            number, sha = data["number"], pr["head"]["sha"]
            if type(number) is not int or not 0 < number < 2**63 or not re.fullmatch("[a-f0-9]{40}", sha):
                raise ValueError()
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
            raise HTTPException(400, "Malformed event") from None
        queued = await run_in_threadpool(queue.enqueue, delivery, repo, number, sha)
        return {"status": "queued" if queued else "duplicate"}

    return app


def from_env():
    load_dotenv(".env")
    return create_app(os.getenv("PATCHLENS_REPO", ""), os.getenv("WEBHOOK_SECRET", ""), Queue())
