# Unions for Spotify

Keep a Spotify playlist synced as the **union** of other playlists. Add a song to any source and it shows up in the union within the hour; remove it and it leaves. Sources can be your playlists, your **Liked Songs**, or **other unions**.

Unions runs on **GitHub Actions in a repo of your own** and is managed from a static dashboard. No server, no database, nothing to pay for.

![Home](docs/screenshots/home.png)

## How it works

```
Dashboard (GitHub Pages)  ──GitHub API──►  your repo: unions.json
                                                │
                              hourly Action ────┤──► Spotify Web API
                                                │
                       unions-state branch ◄────┘ (status, history, encrypted token)
                                                │
                                         ntfy ──► your phone (only when something's wrong)
```

- **`unions.json`** in your repo is the list of unions. The dashboard edits it; you can too.
- **`.github/workflows/sync.yml`** runs `engine/unions.py` every hour (and right after you change `unions.json`, or when you press *Sync* in the dashboard).
- The engine writes its status, run history and the encrypted Spotify token to the **`unions-state`** branch, which the dashboard reads.

## Use it

You need a GitHub account and a Spotify Premium account (Spotify requires Premium for developer apps).

1. **Create your copy:** on this repo, choose **Use this template → Create a new repository**. Private is recommended.
2. **Open the dashboard:** <https://milo18113.github.io/unions/> and follow the setup:
   - paste your repo name and a **fine-grained token** for that repo only, with **Actions**, **Contents** and **Secrets** set to *Read and write*;
   - create an app in the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard), add the Redirect URI the dashboard shows you, and paste the app's **Client ID**;
   - optionally turn on phone alerts with the free [ntfy](https://ntfy.sh) app.
3. **Create a union:** pick its sources, and Unions creates the playlist and starts syncing.

Your tokens never leave your browser or your repo: the GitHub token is stored in your browser only; the Spotify token is stored encrypted on your repo's `unions-state` branch, and its key is a GitHub Actions secret.

## What to expect

| Situation | What Unions does |
|---|---|
| A song is added to a source | It's added to the union on the next run |
| A song is removed from every source | It's removed from the union |
| You add or remove songs in the union by hand | The change is undone. A union is managed: its description says so |
| A source playlist is deleted or you lose access | The union keeps syncing from the other sources and warns you. Songs that came from the missing source stay until you remove it |
| You delete a union | Its playlist is deleted too. Spotify keeps it recoverable for 90 days (account page → *Recover playlists*) |
| Spotify access gets close to 6 months old | You get an alert two weeks before it expires; reconnect in Settings |

Limits worth knowing:

- Spotify only lets apps read **playlists you own or collaborate on**, so other people's playlists can't be sources.
- GitHub may start scheduled runs a few minutes late.
- In **public** repos, GitHub pauses scheduled workflows after 60 days without activity; re-enable it from the Actions tab (or use a private repo).
- Actions minutes: free for public repos; a private repo uses about 720 of the 2,000 free minutes a month.

## Repository layout

```
engine/          Python sync engine (stdlib + cryptography) and its tests
dashboard/       Vue 3 + Vite dashboard (static, talks to GitHub and Spotify from the browser)
.github/workflows/
  sync.yml       hourly sync
  pages.yml      deploys the dashboard to GitHub Pages when DEPLOY_DASHBOARD=true
  ci.yml         tests and build
docs/ARCHITECTURE.md
unions.example.json
```

## Development

```bash
# engine
pip install -r engine/requirements.txt
python -m unittest discover -s engine -p "test_*.py"

# dashboard
cd dashboard
npm ci
npm test
npm run dev        # http://127.0.0.1:5173 — add this exact URL as a Redirect URI in your Spotify app
```

To host your own dashboard, enable GitHub Pages (source: GitHub Actions) and set the repository variable `DEPLOY_DASHBOARD` to `true`.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the data formats, the token flow and the plan for live updates.

---

Unions is an independent project and isn't affiliated with or endorsed by Spotify. Content provided by Spotify.
