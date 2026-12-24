"""Local workbench. The separate webhook service cannot access these routes."""
from pathlib import Path
from time import perf_counter

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .ai_review import ai_review
from .assistant import explain_findings as suggest
from .boundaries import local_lines
from .catalog import RULES
from .changes import review
from .rules import MAX_BYTES

STATIC = Path(__file__).with_name("static")
app = FastAPI(title="PatchLens local review", version="0.2.0-dev")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.mount("/assets", StaticFiles(directory=STATIC), name="assets")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source: str = Field(max_length=MAX_BYTES)
    before: str | None = Field(default=None, max_length=MAX_BYTES)
    ai: bool = False
    check_names: bool = False
    scan: bool = False


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method == "POST":
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return JSONResponse({"detail": "JSON required."}, 415)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Use the local workbench."}, 403)
        length = request.headers.get("content-length", "")
        if not length.isdigit() or len(length) > 6 or int(length) > 600000:
            return JSONResponse({"detail": "Input too large."}, 413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path != "/docs":
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse({"detail": "Use Python text up to 48 KB per file."}, status_code=422)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/workbench")
def workbench():
    return {
        "rules": {code: {"title": rule.title, "severity": rule.severity, "fix": rule.fix,
                         "reason": rule.reasons[0], "test": rule.test}
                  for code, rule in RULES.items()},
        "examples": {
            name: (STATIC / (name + ".txt")).read_text(encoding="utf-8").rstrip("\n")
            for name in ("report", "corrected")
        },
    }


@app.post("/api/review")
def review_code(body: Input):
    start = perf_counter()
    if body.scan and body.ai:
        raise HTTPException(422, "Choose AI explanations or an AI bug scan for this review.")
    if not body.source.strip():
        raise HTTPException(422, "Add some Python code first.")
    try:
        if body.before and (len(body.before.splitlines()) > 1500 or len(body.before.encode()) > MAX_BYTES):
            raise ValueError("Original file exceeds the input limits.")
        report = review(body.source, before=body.before, check_names=body.check_names,
                        probe=body.ai or body.scan)
    except UnicodeError:
        raise HTTPException(422, "Use UTF-8 Python text.") from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    report["ai"] = suggest(body.source, report) if body.ai else {"status": "off"}
    if body.scan:
        covered = {item["line"] for item in report["findings"]}
        compared = local_lines(report)
        report["suggestions"] = ai_review(body.source, report["changed"], rule_lines=covered,
                                          boundary_lines=compared)
    report["elapsed_ms"] = round(1000 * (perf_counter() - start), 2)
    return report
