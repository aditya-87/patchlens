"""One GitHub App installation, scoped to one demo repository."""
import os
from pathlib import Path
import re
import time

import httpx
import jwt
from dotenv import load_dotenv

from .source import MAX_BYTES

MARKER = "<!-- patchlens:summary:v1 -->"


class ApiError(Exception):
    def __init__(self, message, transient=False, delay=0):
        super().__init__(message)
        self.transient = transient
        self.delay = delay


class Stale(Exception):
    """The PR is closed, a draft, from another repo, or has a different head."""


def check_response(response):
    code = response.status_code
    if 200 <= code < 300:
        return
    headers = response.headers
    limited = code == 429 or (code == 403 and (
        "retry-after" in headers or headers.get("x-ratelimit-remaining") == "0"
        or (response.is_stream_consumed and "rate limit" in response.text.lower())))
    if limited:
        delay = int(headers.get("retry-after", "60"))
        if headers.get("x-ratelimit-remaining") == "0":
            delay = max(delay, int(headers.get("x-ratelimit-reset", "0")) - int(time.time()) + 1)
        raise ApiError("GitHub rate limit", True, max(1, delay))
    raise ApiError(f"GitHub HTTP {code}", code >= 500 or code == 408)


class GitHub:
    def __init__(self, repo, app_id, private_key, write=False, transport=None):
        if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo) or repo.split("/")[1] in (".", ".."):
            raise ValueError("Set PATCHLENS_REPO to owner/repository.")
        if not app_id.isdigit():
            raise ValueError("Set GITHUB_APP_ID to the numeric app ID.")
        self.repo = repo.lower()
        self.root = f"/repos/{repo}"
        self.write = write
        now = int(time.time())
        signed = jwt.encode({"iat": now - 60, "exp": now + 480, "iss": app_id},
                            private_key, algorithm="RS256")
        self.client = httpx.Client(
            base_url="https://api.github.com", transport=transport, follow_redirects=False,
            timeout=12, trust_env=False, headers={
                "Authorization": "Bearer " + signed, "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2026-03-10", "User-Agent": "PatchLens/0.1"
            })
        try:
            installation = self.request("GET", self.root + "/installation")
            slug = installation.get("app_slug") or self.request("GET", "/app")["slug"]
            self.login = slug + "[bot]"
            endpoint = f"/app/installations/{int(installation['id'])}/access_tokens"
            token = self.request("POST", endpoint, json={
                "repositories": [repo.split("/")[1]],
                "permissions": {"contents": "read", "pull_requests": "write" if write else "read"}
            })["token"]
            self.client.headers["Authorization"] = "Bearer " + token
        except Exception:
            self.close()
            raise

    @classmethod
    def configured(cls, write=False):
        load_dotenv(".env")
        path = Path(os.getenv("GITHUB_KEY_PATH", "")).expanduser()
        if not path.is_file():
            raise ValueError("Set GITHUB_KEY_PATH to a private key outside this project.")
        if path.resolve().is_relative_to(Path.cwd().resolve()):
            raise ValueError("Move the private key outside this project.")
        return cls(os.getenv("PATCHLENS_REPO", ""), os.getenv("GITHUB_APP_ID", ""),
                   path.read_bytes(), write)

    def close(self):
        self.client.close()

    def request(self, method, path, **kwargs):
        response = self.client.request(method, path, **kwargs)
        check_response(response)
        return response.json()

    def head(self, number, expected=None):
        data = self.request("GET", self.root + f"/pulls/{number}")
        head = data["head"]
        sha = head["sha"]
        if (data["state"] != "open" or data.get("draft")
                or (head["repo"] or {}).get("full_name", "").lower() != self.repo
                or not re.fullmatch("[0-9a-f]{40}", sha) or (expected and sha != expected)):
            raise Stale("Only current, open, non-draft PRs within the configured repository are supported.")
        if data["changed_files"] > 100:
            raise ApiError("Over 100 files. Split this pull request.")
        return sha

    def files(self, number):
        return self.request("GET", self.root + f"/pulls/{number}/files", params={"per_page": 100})

    def source(self, blob):
        if not re.fullmatch("[0-9a-f]{40}", blob):
            raise ValueError("Invalid blob")
        with self.client.stream("GET", self.root + "/git/blobs/" + blob,
                                headers={"Accept": "application/vnd.github.raw+json"}) as response:
            check_response(response)
            result = bytearray()
            for part in response.iter_bytes(8192):
                result.extend(part)
                if len(result) > MAX_BYTES:
                    raise ValueError("Oversize file")
            return result.decode("utf-8-sig")

    def previous(self, number):
        for page in range(1, 4):
            comments = self.request("GET", self.root + f"/issues/{number}/comments",
                                    params={"per_page": 100, "page": page})
            for comment in comments:
                author = comment.get("user") or {}
                if (author.get("login") == self.login and author.get("type") == "Bot"
                        and (comment.get("body") or "").startswith(MARKER)):
                    return comment
            if len(comments) < 100:
                return None
        raise ApiError("Too many comments to reconcile safely.")

    def publish(self, number, sha, body):
        if not self.write:
            raise ApiError("Read-only preview")
        previous = self.previous(number)
        self.head(number, sha)
        if previous:
            if previous["body"] == body:
                return "unchanged"
            self.request("PATCH", self.root + f"/issues/comments/{int(previous['id'])}", json={"body": body})
            return "updated"
        self.request("POST", self.root + f"/issues/{number}/comments", json={"body": body})
        return "created"
