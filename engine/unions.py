#!/usr/bin/env python3
"""
Unions sync engine.

Keeps each configured "union" playlist on Spotify equal to the union of its
sources (playlists, Liked Songs or other unions). Runs on GitHub Actions.

Inputs
  unions.json          config in the repo (written by the dashboard)
  unions-state branch  state.json, token.json, cache.json (written by this
                       script, token.json also by the dashboard)

Environment
  GITHUB_REPOSITORY, GITHUB_TOKEN   provided by Actions
  UNIONS_KEY                        secret: base64 AES-256 key for token.json
  NTFY_TOPIC                        secret, optional: phone alerts via ntfy
  NTFY_SERVER                       optional, default https://ntfy.sh
  UNION_FILTER                      optional: sync only this union id
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

STATE_BRANCH = "unions-state"
TOKEN_AAD = b"unions-token-v1"
TOKEN_LIFETIME_DAYS = 180
TOKEN_WARN_DAYS = 14
MAX_RUNS = 200
MAX_LISTED_TRACKS = 50
DESCRIPTION_LIMIT = 300
SPOTIFY_API = "https://api.spotify.com/v1"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #

def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def iso(t: dt.datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


def parse_iso(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


class HttpError(Exception):
    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"HTTP {status} for {url}: {body[:300]}")
        self.status = status
        self.body = body
        self.url = url


def http(method: str, url: str, *, headers=None, body=None, form=None, retries=5):
    """JSON-over-HTTP with retries for 429 and 5xx. Returns parsed JSON or text."""
    headers = dict(headers or {})
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read().decode("utf-8")
                if not raw:
                    return {}
                if "json" in (r.headers.get("Content-Type") or ""):
                    return json.loads(raw)
                return raw
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            if e.code == 429 and attempt < retries - 1:
                time.sleep(min(int(e.headers.get("Retry-After", "5") or 5), 60) + 1)
                continue
            if e.code >= 500 and attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            raise HttpError(e.code, text, url) from None
        except urllib.error.URLError as e:
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            raise HttpError(0, str(e.reason), url) from None
    raise HttpError(0, "too many retries", url)


def is_transient(e: Exception) -> bool:
    return isinstance(e, HttpError) and (e.status == 0 or e.status == 429 or e.status >= 500)


def friendly_error(e: Exception, signing_in: bool = False) -> str:
    if isinstance(e, HttpError):
        if e.status == 0:
            return "Couldn't reach Spotify. The next run will try again."
        if e.status == 429 or e.status >= 500:
            return f"Spotify had a problem (HTTP {e.status}). The next run will try again."
        if e.status == 401:
            return "Spotify rejected the access token. Reconnect Spotify in Settings."
        if e.status == 403:
            return "Spotify refused access. Check that the playlists are yours and reconnect if needed."
        return f"Spotify answered HTTP {e.status}."
    if signing_in and (isinstance(e, ValueError) or type(e).__name__ in ("InvalidTag", "Error", "KeyError")):
        return "The saved Spotify access couldn't be read. Reconnect Spotify in Settings."
    return f"Unexpected error: {e}"[:300]


# --------------------------------------------------------------------------- #
# Token encryption (AES-256-GCM, same format as the dashboard's WebCrypto)
# --------------------------------------------------------------------------- #

def _aes(key_b64: str):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = base64.b64decode(key_b64.strip())
    if len(key) != 32:
        raise ValueError("UNIONS_KEY must be 32 bytes, base64-encoded")
    return AESGCM(key)


def decrypt_token(doc: dict, key_b64: str) -> str:
    iv = base64.b64decode(doc["iv"])
    ct = base64.b64decode(doc["ct"])
    return _aes(key_b64).decrypt(iv, ct, TOKEN_AAD).decode()


def encrypt_token(refresh_token: str, key_b64: str) -> dict:
    iv = os.urandom(12)
    ct = _aes(key_b64).encrypt(iv, refresh_token.encode(), TOKEN_AAD)
    return {"iv": base64.b64encode(iv).decode(), "ct": base64.b64encode(ct).decode()}


# --------------------------------------------------------------------------- #
# Spotify
# --------------------------------------------------------------------------- #

class ReauthRequired(Exception):
    pass


def refresh_access_token(client_id: str, refresh_token: str):
    """PKCE refresh: client_id in the body, no secret. Returns (access, new_refresh|None)."""
    try:
        res = http("POST", SPOTIFY_TOKEN_URL, form={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
        })
    except HttpError as e:
        if e.status == 400 and "invalid_grant" in e.body:
            raise ReauthRequired() from None
        raise
    return res["access_token"], res.get("refresh_token")


def _track_info(item: dict | None) -> dict | None:
    if not item or item.get("is_local"):
        return None
    uri = item.get("uri") or ""
    if not uri or uri.startswith("spotify:local:"):
        return None
    artists = ", ".join(a.get("name", "") for a in item.get("artists") or [] if a.get("name"))
    if not artists and item.get("show"):
        artists = item["show"].get("name", "")
    return {"uri": uri, "name": item.get("name") or "", "artists": artists}


class Spotify:
    def __init__(self, access_token: str):
        self.h = {"Authorization": f"Bearer {access_token}"}

    def _get(self, url):
        if not url.startswith("http"):
            url = SPOTIFY_API + url
        return http("GET", url, headers=self.h)

    def _paged(self, url):
        """All items of a paged list. If the list changed while paging (you liked a song,
        a playlist got edited), items shift between pages: one shows up twice and another
        is skipped. The count then doesn't match Spotify's total, so read it again."""
        items: list = []
        for _ in range(3):
            items, total, next_url = [], None, url
            while next_url:
                page = self._get(next_url)
                items.extend(page.get("items") or [])
                total = page.get("total", total)
                next_url = page.get("next")
            if total is None or len(items) == total:
                break
        return items

    def playlist(self, pid: str) -> dict:
        return self._get(f"/playlists/{pid}?fields=id,name,description,owner(id),snapshot_id")

    def playlist_tracks(self, pid: str) -> list[dict]:
        out = []
        for entry in self._paged(f"/playlists/{pid}/items?limit=100&additional_types=track,episode"):
            if entry.get("is_local"):
                continue
            info = _track_info(entry.get("item") or entry.get("track"))
            if info:
                out.append(info)
        return out

    def liked_tracks(self) -> list[dict]:
        out = []
        for entry in self._paged("/me/tracks?limit=50"):
            info = _track_info(entry.get("track") or entry.get("item"))
            if info:
                out.append(info)
        return out

    def add(self, pid: str, uris: list[str]):
        for i in range(0, len(uris), 100):
            http("POST", f"{SPOTIFY_API}/playlists/{pid}/items", headers=self.h,
                 body={"uris": uris[i:i + 100]})

    def remove(self, pid: str, uris: list[str]):
        for i in range(0, len(uris), 100):
            http("DELETE", f"{SPOTIFY_API}/playlists/{pid}/items", headers=self.h,
                 body={"items": [{"uri": u} for u in uris[i:i + 100]]})

    def set_description(self, pid: str, description: str):
        http("PUT", f"{SPOTIFY_API}/playlists/{pid}", headers=self.h,
             body={"description": description})


# --------------------------------------------------------------------------- #
# State branch on GitHub (orphan commit, force-updated each run)
# --------------------------------------------------------------------------- #

class GitHubStore:
    FILES = ("state.json", "token.json", "cache.json")

    def __init__(self, repo: str, token: str, api: str = "https://api.github.com"):
        self.repo = repo
        self.api = api.rstrip("/")
        self.h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                  "X-GitHub-Api-Version": "2022-11-28"}

    def read(self, path: str):
        url = f"{self.api}/repos/{self.repo}/contents/{path}?ref={STATE_BRANCH}"
        try:
            text = http("GET", url, headers={**self.h, "Accept": "application/vnd.github.raw+json"})
        except HttpError as e:
            if e.status == 404:
                return None
            raise
        return text if isinstance(text, dict) else json.loads(text)

    def write(self, files: dict[str, dict], message: str):
        base = f"{self.api}/repos/{self.repo}/git"
        tree = http("POST", f"{base}/trees", headers=self.h, body={"tree": [
            {"path": p, "mode": "100644", "type": "blob",
             "content": json.dumps(v, ensure_ascii=False, separators=(",", ":"))}
            for p, v in files.items() if v is not None
        ]})
        commit = http("POST", f"{base}/commits", headers=self.h,
                      body={"message": message, "tree": tree["sha"], "parents": []})
        try:
            http("PATCH", f"{base}/refs/heads/{STATE_BRANCH}", headers=self.h,
                 body={"sha": commit["sha"], "force": True})
        except HttpError as e:
            if e.status not in (404, 422):
                raise
            http("POST", f"{base}/refs", headers=self.h,
                 body={"ref": f"refs/heads/{STATE_BRANCH}", "sha": commit["sha"]})


# --------------------------------------------------------------------------- #
# Pure logic (unit-tested)
# --------------------------------------------------------------------------- #

def source_key(src: dict) -> str:
    return "liked" if src.get("type") == "liked" else f"{src.get('type')}:{src.get('id')}"


def order_unions(unions: list[dict]):
    """Topological order so unions used as sources sync first.

    Returns (ordered_unions, problems) where problems maps union id -> message
    for unions that can't run (bad references, shared targets, loops)."""
    by_id = {u["id"]: u for u in unions}
    problems: dict[str, str] = {}

    targets: dict[str, str] = {}
    for u in unions:
        t = u.get("target")
        if not t:
            problems[u["id"]] = "No target playlist set."
        elif t in targets:
            problems[u["id"]] = f"Uses the same target playlist as “{by_id[targets[t]]['name']}”."
        else:
            targets[t] = u["id"]
    for u in unions:
        for s in u.get("sources") or []:
            if s.get("type") == "union" and s.get("id") not in by_id:
                problems.setdefault(u["id"], f"Source union “{s.get('name', s.get('id'))}” no longer exists.")
            if s.get("type") == "playlist" and s.get("id") == u.get("target"):
                problems.setdefault(u["id"], "A union can't use its own playlist as a source.")
            if s.get("type") == "union" and s.get("id") == u["id"]:
                problems.setdefault(u["id"], "A union can't include itself.")

    deps = {u["id"]: [s["id"] for s in u.get("sources") or []
                      if s.get("type") == "union" and s.get("id") in by_id and s.get("id") != u["id"]]
            for u in unions}

    ordered, state = [], {}

    def visit(uid, path):
        if state.get(uid) == "done":
            return True
        if state.get(uid) == "visiting":
            loop = path[path.index(uid):] + [uid]
            names = " → ".join(by_id[x]["name"] for x in loop)
            for x in loop:
                problems.setdefault(x, f"These unions include each other in a loop: {names}.")
            return False
        state[uid] = "visiting"
        ok = True
        for d in deps[uid]:
            ok = visit(d, path + [uid]) and ok
        state[uid] = "done"
        ordered.append(by_id[uid])
        return ok

    for u in unions:
        visit(u["id"], [])
    # A union whose dependency has a problem still runs, using that union's
    # playlist as it is; only the broken ones are skipped.
    return ordered, problems


def plan_changes(desired: list[str], current: list[str], last_target: list[str] | None):
    """Strict mirror: target becomes exactly `desired`.

    Returns dict with to_add (in desired order), to_remove, restored (songs
    removed by hand that come back) and undone (songs added by hand that go)."""
    cur = set(current)
    want = set(desired)
    last = set(last_target or [])
    to_add = [u for u in dict.fromkeys(desired) if u not in cur]
    to_remove = [u for u in dict.fromkeys(current) if u not in want]
    restored = [u for u in to_add if u in last] if last_target is not None else []
    undone = [u for u in to_remove if u not in last] if last_target is not None else []
    return {"to_add": to_add, "to_remove": to_remove, "restored": restored, "undone": undone}


def build_description(source_names: list[str]) -> str:
    names = [n for n in source_names if n]
    tail = " Don't add or remove songs here: changes are undone every hour."
    for shown in range(len(names), 0, -1):
        listed = " + ".join(names[:shown])
        more = f" and {len(names) - shown} more" if shown < len(names) else ""
        text = f"Auto-synced by Unions from {listed}{more}.{tail}"
        if len(text) <= DESCRIPTION_LIMIT:
            return text
    return f"Auto-synced by Unions.{tail}"


def token_status(token_doc: dict, now: dt.datetime) -> dict:
    authorized = parse_iso(token_doc["authorized_at"])
    expires = authorized + dt.timedelta(days=TOKEN_LIFETIME_DAYS)
    return {"authorized_at": iso(authorized), "expires_at": iso(expires),
            "days_left": (expires - now).days}


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #

class Engine:
    def __init__(self, config: dict, store, key_b64: str, *, spotify_factory=Spotify,
                 refresh=refresh_access_token, notify=None, now=now_utc, run_info=None,
                 union_filter: str | None = None):
        self.config = config
        self.store = store
        self.key = key_b64
        self.spotify_factory = spotify_factory
        self.refresh = refresh
        self.notify = notify or (lambda *a, **k: None)
        self.now = now
        self.run_info = run_info or {}
        self.union_filter = union_filter or None

    # -- persistence -------------------------------------------------------- #
    def load(self):
        self.state = self.store.read("state.json") or {"version": 1, "unions": {}, "runs": [], "alerts": {}}
        self.state.setdefault("unions", {})
        self.state.setdefault("runs", [])
        self.state.setdefault("alerts", {})
        self.cache = self.store.read("cache.json") or {}
        self.token_doc = self.store.read("token.json")

    def save(self, message: str):
        # The dashboard may have reconnected Spotify while we ran: keep the newer token.
        remote = self.store.read("token.json")
        if remote and self.token_doc and remote.get("gen", 0) > self.token_doc.get("gen", 0):
            self.token_doc = remote
        self.state["updated_at"] = iso(self.now())
        self.store.write({"state.json": self.state, "token.json": self.token_doc,
                          "cache.json": self.cache}, message)

    # -- alerts ------------------------------------------------------------- #
    def _alerts_enabled(self, kind: str) -> bool:
        return ((self.config.get("settings") or {}).get("alerts") or {}).get(kind, True)

    def _raise_alert(self, key: str, title: str, message: str, kind: str = "problems"):
        active = self.state["alerts"].setdefault("active", {})
        if key in active:
            return
        active[key] = iso(self.now())
        if self._alerts_enabled(kind):
            self.notify(title, message)

    def _clear_alerts(self, keep: set[str]):
        active = self.state["alerts"].setdefault("active", {})
        for key in list(active):
            if key not in keep:
                del active[key]

    # -- main --------------------------------------------------------------- #
    def run(self) -> dict:
        started = self.now()
        self.load()
        run = {"id": str(self.run_info.get("id") or int(started.timestamp())),
               "started_at": iso(started), "trigger": self.run_info.get("trigger", "manual"),
               "url": self.run_info.get("url"), "state": "ok", "results": []}
        if self.union_filter:
            run["only"] = self.union_filter
        keep_alerts: set[str] = set()

        def finish(message: str):
            run["finished_at"] = iso(self.now())
            run["duration_s"] = int((parse_iso(run["finished_at"]) - started).total_seconds())
            self.state["runs"] = [run] + [r for r in self.state["runs"] if r.get("id") != run["id"]]
            self.state["runs"] = self.state["runs"][:MAX_RUNS]
            if not self.union_filter:
                self._clear_alerts(keep_alerts)
            self.save(message)
            return run

        if not self.token_doc:
            run["state"] = "failed"
            run["error"] = "Spotify isn't connected yet. Open the dashboard and connect it."
            return finish("Sync skipped: Spotify not connected")

        tstat = token_status(self.token_doc, started)
        self.state["token"] = tstat

        try:
            refresh_token = decrypt_token(self.token_doc, self.key)
            access, rotated = self.refresh(self.token_doc["client_id"], refresh_token)
        except ReauthRequired:
            run["state"] = "failed"
            run["error"] = "Spotify access expired or was revoked. Reconnect Spotify in Settings."
            self.state["token"]["needs_reconnect"] = True
            keep_alerts.add("reauth")
            self._raise_alert("reauth", "Unions: reconnect Spotify",
                              "Spotify access expired, so syncing stopped. Open Settings → Reconnect.", "token")
            return finish("Sync failed: Spotify needs reconnecting")
        except Exception as e:  # wrong key, corrupt token, network
            run["state"] = "failed"
            run["error"] = friendly_error(e, signing_in=True)
            fails = self.state["alerts"].get("signin_failures", 0) + 1
            self.state["alerts"]["signin_failures"] = fails
            keep_alerts.add("signin")
            if fails >= 2 or not is_transient(e):  # one network blip isn't worth a phone alert
                self._raise_alert("signin", "Unions: couldn't sign in to Spotify", run["error"])
            return finish("Sync failed: Spotify sign-in")
        self.state["alerts"]["signin_failures"] = 0

        if rotated and rotated != refresh_token:
            self.token_doc = {**self.token_doc, **encrypt_token(rotated, self.key),
                              "rotated_at": iso(self.now())}
            self.save("Save rotated Spotify token")  # right away, before anything can fail

        if tstat["days_left"] <= TOKEN_WARN_DAYS:
            key = "token-expiring"
            keep_alerts.add(key)
            self._raise_alert(key, "Unions: Spotify access expires soon",
                              f"Reconnect Spotify in Settings within {max(tstat['days_left'], 0)} days "
                              "to keep your unions syncing.", "token")

        sp = self.spotify_factory(access)
        unions = self.config.get("unions") or []
        ordered, problems = order_unions(unions)
        settings = self.config.get("settings") or {}
        targets_by_union = {u["id"]: u.get("target") for u in unions}

        for u in ordered:
            if self.union_filter and u["id"] != self.union_filter:
                continue
            if settings.get("paused") or u.get("paused"):
                self._record(u, run, {"state": "paused", "message": "Paused"})
                continue
            if u["id"] in problems:
                key = f"problem:{u['id']}:{problems[u['id']]}"
                keep_alerts.add(key)
                self._raise_alert(key, f"Unions: {u['name']} can't sync", problems[u["id"]])
                self._record(u, run, {"state": "error", "message": problems[u["id"]]})
                continue
            try:
                result = self._sync_union(sp, u, targets_by_union)
            except Exception as e:  # keep going with the other unions
                result = {"state": "error", "message": friendly_error(e)}
                prev = self.state["unions"].get(u["id"], {}).get("state")
                if is_transient(e) and prev != "error":
                    result["quiet"] = True  # alert only if it fails again next hour
            if result.pop("quiet", False):
                pass
            elif result["state"] in ("error", "warning"):
                key = f"problem:{u['id']}:{result.get('alert_key', result['message'])}"
                keep_alerts.add(key)
                self._raise_alert(key, f"Unions: {u['name']} needs attention", result["message"])
            result.pop("alert_key", None)
            self._record(u, run, result)

        # Drop state of unions that no longer exist
        ids = {u["id"] for u in unions}
        self.state["unions"] = {k: v for k, v in self.state["unions"].items() if k in ids}
        self.cache = {k: v for k, v in self.cache.items() if k in ids}

        states = {r["state"] for r in run["results"]}
        run["state"] = "failed" if "error" in states else "warning" if "warning" in states else "ok"
        changed = sum(r.get("added", 0) + r.get("removed", 0) for r in run["results"])
        return finish(f"Sync: {len(run['results'])} unions, {changed} changes")

    def _record(self, u: dict, run: dict, result: dict):
        entry = {"union": u["id"], "name": u["name"], **result}
        run["results"].append(entry)
        prev = self.state["unions"].get(u["id"], {})
        summary = {
            "state": result["state"],
            "message": result.get("message"),
            "last_run": run["started_at"],
            "last_sync": run["started_at"] if result["state"] in ("synced", "warning") else prev.get("last_sync"),
            "tracks": result.get("tracks", prev.get("tracks")),
            "sources": result.get("sources", prev.get("sources", [])),
        }
        self.state["unions"][u["id"]] = summary

    def _sync_union(self, sp: Spotify, u: dict, targets_by_union: dict) -> dict:
        now = iso(self.now())
        cache = self.cache.setdefault(u["id"], {"target": None, "sources": {}})
        prev_sources = {s["key"]: s for s in (self.state["unions"].get(u["id"], {}).get("sources") or [])}
        info: dict[str, dict] = {}
        desired: list[str] = []
        source_report, missing = [], []

        for src in u.get("sources") or []:
            key = source_key(src)
            name = src.get("name") or key
            try:
                if src["type"] == "liked":
                    tracks = sp.liked_tracks()
                elif src["type"] == "playlist":
                    tracks = sp.playlist_tracks(src["id"])
                elif src["type"] == "union":
                    tracks = sp.playlist_tracks(targets_by_union[src["id"]])
                else:
                    raise ValueError(f"Unknown source type {src['type']}")
            except HttpError as e:
                if e.status in (403, 404):
                    kept = cache["sources"].get(key) or []
                    since = prev_sources.get(key, {}).get("missing_since") or now
                    missing.append(name)
                    source_report.append({"key": key, "type": src["type"], "name": name,
                                          "state": "missing", "tracks": len(kept), "missing_since": since})
                    for uri in kept:
                        if uri not in info:
                            info[uri] = {"uri": uri, "name": "", "artists": ""}
                        desired.append(uri)
                    continue
                raise
            uris = [t["uri"] for t in tracks]
            for t in tracks:
                info.setdefault(t["uri"], t)
            desired.extend(uris)
            cache["sources"][key] = list(dict.fromkeys(uris))
            source_report.append({"key": key, "type": src["type"], "name": name,
                                  "state": "ok", "tracks": len(set(uris))})

        # forget caches of sources that were removed from the config
        keys = {source_key(s) for s in u.get("sources") or []}
        cache["sources"] = {k: v for k, v in cache["sources"].items() if k in keys}

        try:
            playlist = sp.playlist(u["target"])
            current_tracks = sp.playlist_tracks(u["target"])
        except HttpError as e:
            if e.status in (403, 404):
                return {"state": "error", "sources": source_report,
                        "message": "The union's playlist was deleted or can't be reached. "
                                   "Edit the union to pick or create a new one."}
            raise
        current = [t["uri"] for t in current_tracks]
        for t in current_tracks:
            info.setdefault(t["uri"], t)

        desired = list(dict.fromkeys(desired))
        if len(missing) == len(u.get("sources") or []) and missing:
            return {"state": "warning", "sources": source_report, "tracks": len(set(current)),
                    "added": 0, "removed": 0, "restored": 0,
                    "message": "All sources are missing, so nothing was changed.",
                    "alert_key": "all-missing"}

        plan = plan_changes(desired, current, cache.get("target"))
        if plan["to_remove"]:
            sp.remove(u["target"], plan["to_remove"])
        if plan["to_add"]:
            sp.add(u["target"], plan["to_add"])

        note = build_description([s.get("name") or "" for s in u.get("sources") or []])
        if html.unescape(playlist.get("description") or "").strip() != note:
            sp.set_description(u["target"], note)

        cache["target"] = desired

        def listing(uris):
            return [{"name": info.get(x, {}).get("name", ""), "artists": info.get(x, {}).get("artists", "")}
                    for x in uris[:MAX_LISTED_TRACKS]]

        result = {
            "state": "synced", "tracks": len(desired), "sources": source_report,
            "added": len(plan["to_add"]), "removed": len(plan["to_remove"]),
            "restored": len(plan["restored"]), "undone": len(plan["undone"]),
            "added_tracks": listing(plan["to_add"]), "removed_tracks": listing(plan["to_remove"]),
        }
        if missing:
            quoted = ", ".join(f"“{m}”" for m in missing)
            result["state"] = "warning"
            result["message"] = (f"{quoted} {'is' if len(missing) == 1 else 'are'} missing "
                                 "(deleted or no access). Still syncing from the other sources.")
            result["alert_key"] = "missing:" + ",".join(sorted(missing))
        return result


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #

def ntfy_sender(topic: str | None, server: str, click: str | None):
    if not topic:
        return None

    def send(title: str, message: str):
        # JSON publishing keeps titles UTF-8 safe (headers would be latin-1 only)
        body = {"topic": topic, "title": title, "message": message, "tags": ["warning"]}
        if click:
            body["click"] = click
        try:
            http("POST", server.rstrip("/") + "/", body=body, retries=2)
        except Exception as e:  # alerts must never break a sync
            print(f"::warning::Couldn't send phone alert: {e}")
    return send


def main() -> int:
    config_path = os.environ.get("UNIONS_CONFIG", "unions.json")
    if not os.path.exists(config_path):
        print("No unions.json yet. Open the dashboard to create your first union.")
        return 0
    with open(config_path, encoding="utf-8") as f:
        config = json.load(f)
    if not config.get("unions"):
        print("No unions configured yet.")
        return 0
    key = os.environ.get("UNIONS_KEY")
    if not key:
        print("UNIONS_KEY secret is missing. Finish the setup in the dashboard.")
        return 0

    repo = os.environ["GITHUB_REPOSITORY"]
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    run_id = os.environ.get("GITHUB_RUN_ID")
    event = os.environ.get("GITHUB_EVENT_NAME", "manual")
    trigger = {"schedule": "schedule", "workflow_dispatch": "manual", "push": "config"}.get(event, event)
    settings = config.get("settings") or {}
    engine = Engine(
        config,
        GitHubStore(repo, os.environ["GITHUB_TOKEN"], os.environ.get("GITHUB_API_URL", "https://api.github.com")),
        key,
        notify=ntfy_sender(os.environ.get("NTFY_TOPIC"), os.environ.get("NTFY_SERVER") or "https://ntfy.sh",
                           settings.get("dashboard_url")),
        run_info={"id": run_id, "trigger": trigger,
                  "url": f"{server}/{repo}/actions/runs/{run_id}" if run_id else None},
        union_filter=(os.environ.get("UNION_FILTER") or "").strip() or None,
    )
    run = engine.run()
    for r in run["results"]:
        print(f"{r['name']}: {r['state']} +{r.get('added', 0)} -{r.get('removed', 0)}"
              + (f" ({r['message']})" if r.get("message") else ""))
    if run.get("error"):
        print(f"::warning::{run['error']}")
    print(f"Run state: {run['state']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
