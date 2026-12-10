# Architecture

Unions has no server of its own. Each user's GitHub repo is the database and GitHub Actions is the worker; the dashboard is a static page that talks to GitHub and Spotify straight from the browser.

## Pieces

| Piece | Where | Job |
|---|---|---|
| `unions.json` | user's repo, default branch | Config: unions, their sources and settings. Written by the dashboard |
| `engine/unions.py` | user's repo | Sync engine, run by `sync.yml` |
| `unions-state` branch | user's repo | `state.json` (status + last 200 runs), `cache.json` (last known songs), `token.json` (encrypted Spotify token) |
| Secrets | user's repo | `UNIONS_KEY` (AES key for `token.json`), `NTFY_TOPIC` (optional) |
| Dashboard | GitHub Pages of the main repo | Static Vue app shared by every user; it keeps nothing of its own |

## `unions.json`

```json
{
  "version": 1,
  "settings": {
    "paused": false,
    "alerts": { "problems": true, "token": true },
    "spotify_client_id": "…",
    "dashboard_url": "https://milo18113.github.io/unions/"
  },
  "unions": [
    {
      "id": "u_k3j2h1x9a0",
      "name": "All Techno",
      "target": "<spotify playlist id>",
      "color": "#1E3264",
      "paused": false,
      "sources": [
        { "type": "playlist", "id": "<id>", "name": "Dark Techno" },
        { "type": "liked", "name": "Liked Songs" },
        { "type": "union", "id": "u_…", "name": "Sunday House" }
      ]
    }
  ]
}
```

Rules the engine enforces (and the dashboard checks before saving):

- Each target playlist belongs to one union, and a union can't use its own playlist as a source.
- Unions used as sources sync first (topological order). Loops are rejected and reported.

## A sync run

1. Read `unions.json`, then `state.json`, `cache.json` and `token.json` from `unions-state`.
2. Decrypt the refresh token with `UNIONS_KEY` and refresh it (PKCE: client id, no secret). If Spotify rotates the refresh token, the new one is encrypted and saved **immediately**, before anything else can fail.
3. For each union, in dependency order:
   - read every source; a source that answers 403/404 is **missing**: its last known songs (from `cache.json`) are kept;
   - `desired` = union of all sources, in source order, deduplicated;
   - remove what's in the playlist but not in `desired`, add what's missing (100 per request);
   - rewrite the playlist description if it changed;
   - record added/removed/restored/undone counts and up to 50 song names each way.
4. Write `state.json`, `cache.json` and `token.json` as **one orphan commit** that force-updates `unions-state`, so the branch never grows.

Safety rules:

- If **all** sources of a union are missing, nothing is changed.
- One network blip doesn't page you: sign-in and transient Spotify errors alert only when they repeat on the next run.
- Alerts are deduplicated: each problem alerts once until it's resolved.

`sync.yml` uses a `concurrency` group, so a manual sync and the hourly run never overlap.

## Tokens

- **GitHub:** a fine-grained token for one repo (Actions, Contents, Secrets: read and write), kept in the browser's `localStorage` only.
- **Spotify:** the dashboard signs in twice with PKCE (no client secret anywhere):
  1. a session for the dashboard itself (listing playlists, creating and deleting union playlists, uploading the cover of playlists it creates, which adds the `ugc-image-upload` scope), kept in `localStorage`;
  2. a separate authorization for the hourly job. The dashboard makes a fresh random AES-256 key, stores it as the `UNIONS_KEY` secret (GitHub encrypts it with the repo's public key, via libsodium), encrypts the refresh token with it (AES-GCM, AAD `unions-token-v1`) and writes `token.json` to `unions-state`.
- Spotify refresh tokens expire **6 months after authorization**, whatever happens in between. The engine warns 14 days ahead; *Reconnect* repeats step 2.
- `token.json` carries `gen` (the authorization time). If the dashboard reconnects while a run is in progress, the engine keeps the newer token instead of overwriting it.

Known risk: Spotify doesn't document whether a new authorization revokes older refresh tokens for the same app. The dashboard's own session is created first and the job's token last, so if that ever happens it's the dashboard session that breaks (and it just asks you to sign in again), not the hourly job.

## Spotify API notes (Development Mode, 2026)

- Playlist items use `/playlists/{id}/items` (the old `/tracks` endpoints were removed); items are under `item`.
- Only playlists the user owns or collaborates on return their items.
- Deleting a playlist is `DELETE /me/library?uris=spotify:playlist:{id}`; Spotify keeps it recoverable for 90 days.
- Covers: `PUT /playlists/{id}/images` with a base64 JPEG (max 256 KB). The dashboard draws it on a canvas (640×640) right after creating the playlist; the engine never changes covers.
- Development Mode apps need the owner to have Premium and allow up to 5 authorized users per Client ID. That's why every user brings their own Spotify app.

## Future: live updates (not built)

The hourly schedule is a deliberate trade-off: GitHub Actions is free and needs no server. Live updates need a different architecture, kept separate so the current one stays simple:

- **No push from Spotify.** The Web API has no webhooks for playlist changes, so "live" means polling more often.
- **Cheap change detection.** Each playlist has a `snapshot_id` that changes on every edit. A poller can fetch just `snapshot_id` for every source (one small request each) and run a full sync only when one changed. Liked Songs has no snapshot id; compare the first page instead.
- **Where to run it.** GitHub Actions can't run more often than every 5 minutes and wastes minutes on polling. Better options:
  - a small always-on worker (Cloudflare Workers cron every minute, Fly.io, a Raspberry Pi) that polls snapshot ids and, on a change, calls `POST /repos/{repo}/dispatches` to start the existing `sync.yml`, so the engine stays the single writer;
  - or a browser-side "live mode" in the dashboard that polls while the tab is open.
- **Limits.** Development Mode quotas are per developer account; polling every minute for many playlists needs backoff on 429 and a cap on how many unions are live.
- **Token.** The worker would need its own Spotify authorization (another PKCE token) stored in its own secret store, independent of the hourly job.
