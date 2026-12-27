"""Preview or publish a bounded PR summary. CLI defaults to no comment writes."""
import argparse
from contextlib import closing
import os
import re
import time

import httpx
import jwt
from dotenv import load_dotenv

from .ai_review import ai_review
from .assistant import BUDGET_SECONDS, suggest
from .changes import added_lines, review
from .github import ApiError, GitHub, MARKER, Stale
from .store import ATTEMPTS, Queue


def plain(text):
    # Keep untrusted file names and suggestions inside one Markdown code span.
    return re.sub(r"[^a-zA-Z0-9 .,/()_:+=?-]", "_", text)[:220]


def summarize(api, number, sha, ai=False, *, scan=False):
    scan_notes = []
    deadline = time.monotonic() + BUDGET_SECONDS
    files = api.files(number)
    checked = skipped = ignored = hidden = total = 0
    rows = []
    tip = None
    for file in files:
        name = file["filename"]
        if not name.endswith(".py") or file["status"] == "removed":
            ignored += 1
            continue
        if checked + skipped >= 10 or not file.get("patch"):
            skipped += 1
            continue
        try:
            text = api.source(file["sha"])
            changed = added_lines(file["patch"], source=text)
            if len(changed) != file["additions"]:
                raise ValueError("Incomplete patch")
            report = review(text, changed=changed, check_names=True,
                            package=name.rsplit("/", 1)[-1] == "__init__.py")
        except ValueError:
            skipped += 1
            continue
        hidden += report["filtered"]
        checked += 1
        total += len(report["findings"])
        for issue in report["findings"][:max(0, 12-len(rows))]:
            rows.append(f"- `{plain(name)}:{issue['line']}` **{issue['code']}** {issue['title']}. {issue['fix']}")
        if scan and changed:
            covered = {item["line"] for item in report["findings"]}
            preview = ai_review(text, changed, deadline=deadline, rule_lines=covered)
            scan_notes.append(f"`{plain(name)}` · {preview['status']} · {len(preview['findings'])} suggestions · "
                              f"{preview['rejected']} rejected · {preview['skipped_rule_lines']} lines with "
                              f"rule findings excluded · {preview['failed_blocks']} blocks missed")
            for note in preview["findings"]:
                scan_notes.append(f"- L{note['line']} {note['severity']} · `{plain(note['evidence'])}` "
                                  f"· {plain(note['problem'])} Test idea · {plain(note['test'])}")
        if ai and tip is None and changed:
            item = suggest(text, report)
            if item["status"] == "ready":
                label = ("Selected by local AI from rule explanations"
                         if item.get("observation_source") == "ai_selected" else "Local AI · verify manually")
                tip = (f"**{label}** `{plain(name)}:{item['line']}`\n\n"
                       f"Observation: `{plain(item['observation'])}`\n\nTest idea: `{plain(item['test'])}`")
            else:
                tip = "Local AI: " + item["status"] + ". Rule checks are independent."
                if item.get("rule_explanation"):
                    tip += (f"\n\n**Rule-based explanation** `{plain(name)}:{item['line']}`\n\n"
                            f"{plain(item['rule_explanation'])}\n\nRule-based check: {plain(item['rule_test'])}")
    summary = [MARKER, f"## PatchLens · {total} finding(s) on changed lines",
               f"Commit `{sha[:12]}` · {checked} Python files checked · {skipped} skipped · "
               f"{ignored} removed or non-Python · {hidden} existing findings hidden."]
    if skipped:
        summary.append("**Partial review.** Check file size, syntax, missing patches and the ten-file limit.")
    if rows:
        summary.append("\n".join(rows))
    if total > len(rows):
        summary.append(f"Showing {len(rows)} of {total} findings.")
    if scan_notes:
        summary.append("**Local AI suggestions · verify manually · preview only**\n\n" + "\n".join(scan_notes))
    if tip:
        summary.append(tip)
    summary.append("Advisory only. Static checks cannot verify correctness.")
    return "\n\n".join(summary)


def run_job(queue, make_api):
    job = queue.claim()
    if not job:
        return "idle"
    reason, delay = "", 0
    try:
        with closing(make_api()) as api:
            if api.repo != job["repo"]:
                raise ApiError("Repository mismatch")
            sha = api.head(job["pr"], job["sha"])
            body = summarize(api, job["pr"], sha)
            if not queue.renew(job):
                return "lease lost"
            api.publish(job["pr"], sha, body)
            state = "done"
    except Stale:
        state = "stale"
    except ApiError as exc:
        state, reason, delay = "retry" if exc.transient else "failed", str(exc), exc.delay
    except httpx.TransportError:
        state, reason = "retry", "Network error"
    except (OSError, ValueError, KeyError, TypeError, jwt.PyJWTError):
        state, reason = "failed", "Check app configuration and API response"
    if state == "retry" and job["attempts"] >= ATTEMPTS:
        state = "failed"
    if not queue.complete(job, state, reason, delay):
        return "lease lost"
    return state


def main():
    parser = argparse.ArgumentParser(prog="python -m lens.bot")
    parser.add_argument("action", choices=["preview", "post", "worker", "status"])
    parser.add_argument("number", nargs="?", type=int)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--scan", action="store_true", help="Preview extra local AI suggestions on edited lines")
    modes.add_argument("--ai", action="store_true", help="Explain one finding in a read-only preview")
    parser.add_argument("--sha", help="Full commit to publish after preview")
    parser.add_argument("--publish", action="store_true", help="Allow this worker to comment")
    args = parser.parse_args()
    if (args.ai or args.scan) and args.action != "preview":
        parser.error("AI text is preview-only. Publish the deterministic rules without --ai or --scan.")
    if args.action == "status":
        print(Queue().counts())
        return
    if args.action == "worker":
        load_dotenv(".env")
        if not args.publish or not all(os.getenv(k) for k in ("GITHUB_KEY_PATH", "GITHUB_APP_ID", "PATCHLENS_REPO")):
            parser.error("Configure .env and pass --publish to enable automatic PR comments.")
        queue = Queue()
        print("Worker active. Queued reviews can post GitHub comments. Ctrl+C stops it.")
        while True:
            state = run_job(queue, lambda: GitHub.configured(write=True))
            if state != "idle":
                print(state, queue.counts(), flush=True)
            time.sleep(2)
    if not args.number or args.number < 1:
        parser.error("Give a positive pull request number.")
    post = args.action == "post"
    if post and not re.fullmatch("[0-9a-f]{40}", args.sha or ""):
        parser.error("Preview first and pass its complete --sha value.")
    try:
        with closing(GitHub.configured(write=post)) as api:
            sha = api.head(args.number, args.sha)
            body = summarize(api, args.number, sha, args.ai, scan=args.scan)
            if post:
                print(api.publish(args.number, sha, body))
            else:
                api.head(args.number, sha)
                print(f"Read-only preview for {api.repo} #{args.number}\nSHA {sha}\n\n{body}")
    except (Stale, ApiError) as exc:
        parser.error(str(exc))
    except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError, jwt.PyJWTError):
        parser.error("Check .env, App ID, installation, private key path, PR number and network access.")


if __name__ == "__main__":
    main()
