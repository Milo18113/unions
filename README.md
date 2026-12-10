# Unions for Spotify

Keep a Spotify playlist synced as the **union** of other playlists. Add a song to any source and it shows up in the union within the hour; remove it everywhere and it leaves. Sources can be your playlists, your **Liked Songs**, or **other unions**.

Unions runs on **GitHub Actions in a repo of your own** and is managed from a web dashboard. There's no server, no database and nothing to pay for.

**Dashboard:** <https://milo18113.github.io/unions/>

![Home screen of the dashboard](docs/screenshots/home.png)

## Features

- **Unions of anything you own:** playlists, Liked Songs, and other unions (Unions syncs them in the right order and refuses loops).
- **Managed playlists:** each union is exactly the sum of its sources. Songs added or removed by hand are undone, and the playlist's description says so.
- **Covers:** playlists that Unions creates get a cover in the union's color with its circles. Change it any time in Spotify: Unions never touches covers after that.
- **Safe with missing sources:** if a source playlist is deleted or you lose access, the union keeps syncing from the others and warns you. Its songs stay until you remove that source.
- **Hourly sync**, plus right after you change a union and whenever you press *Sync*.
- **History:** every run, what changed and which songs came and went.
- **Phone alerts** (optional, via [ntfy](https://ntfy.sh)) only when something needs you.
- **Your data stays yours:** everything lives in your GitHub repo and your browser.

## How it works

```
Dashboard (GitHub Pages)  ──GitHub API──►  your repo: unions.json
                                                │
                              hourly Action ────┤──► Spotify Web API
                                                │
                       unions-state branch ◄────┘  status, history, encrypted token
                                                │
                                         ntfy ──► your phone (only when something's wrong)
```

1. The dashboard writes your unions to **`unions.json`** in your repo.
2. **`.github/workflows/sync.yml`** runs **`engine/unions.py`** every hour, right after `unions.json` changes, and when you press *Sync*.
3. The engine updates your Spotify playlists and writes its status, history and the encrypted Spotify token to the **`unions-state`** branch, which the dashboard reads.

More detail in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Make your own copy

Everyone runs Unions in their own repo, with their own GitHub Actions minutes and their own Spotify app. It takes about 15 minutes.

### What you need

- A GitHub account.
- A **Spotify Premium** account. Spotify requires Premium for developer apps.

### 1. Create your repo from the template

Open **[Use this template → Create a new repository](https://github.com/Milo18113/unions/generate)**.

- **Repository name:** anything, for example `my-unions`.
- **Visibility:** **Private** is recommended (see [costs](#costs-and-limits)).
- Leave *Include all branches* off.

Your repo now has the engine and the hourly workflow. It does nothing until you finish the setup.

### 2. Create a GitHub token for that repo

The dashboard needs a token to read and write your repo from your browser.

1. Open the **[pre-filled token page](https://github.com/settings/personal-access-tokens/new?name=Unions&description=Unions+dashboard&expires_in=365&contents=write&actions=write&secrets=write)**.
2. Under **Repository access**, choose **Only select repositories** and pick the repo from step 1.
3. Check that the permissions are:

   | Permission | Access | Why |
   |---|---|---|
   | Contents | Read and write | Save `unions.json`, read the sync status |
   | Actions | Read and write | Start a sync, see if one is running |
   | Secrets | Read and write | Save the encryption key and the alerts topic |
   | Metadata | Read-only | Added automatically |

4. **Generate token** and copy it (`github_pat_…`). You'll paste it in step 4.

### 3. Create a Spotify app

1. Go to the **[Spotify Developer Dashboard](https://developer.spotify.com/dashboard/create)** and sign in.
2. Fill in:
   - **App name / description:** anything, for example "Unions".
   - **Redirect URI:** `https://milo18113.github.io/unions/` (exactly, with the final slash). Click **Add**.
   - **Which API/SDKs are you planning to use?** tick **Web API**.
3. Accept the terms and **Save**.
4. Open **Settings** and copy the **Client ID**. You don't need the client secret: Unions never uses it.

### 4. Run the setup in the dashboard

Open **<https://milo18113.github.io/unions/>** and follow the three steps:

1. **GitHub:** your repo as `owner/name` and the token from step 2.
2. **Spotify:** paste the Client ID and press **Connect Spotify**. You'll sign in on Spotify and come back twice: once for the dashboard and once for the hourly sync.
3. **Phone alerts (optional):** install **ntfy** on your phone and subscribe to the topic the dashboard gives you.

### 5. Create your first union

**New union** → name it → pick its sources → **Create union**. Unions creates the playlist in your library and the first sync starts within a minute.

## What to expect

| Situation | What Unions does |
|---|---|
| A song is added to a source | It's added to the union on the next run |
| A song is removed from every source | It's removed from the union |
| You add or remove songs in the union by hand | The change is undone on the next run |
| A source is deleted or you lose access to it | The union keeps syncing from the other sources and warns you. Its songs stay until you remove it |
| You delete a union | Its playlist is deleted from your library. Spotify keeps it recoverable for 90 days (account page → *Recover playlists*) |
| Spotify access is about to expire (every 6 months) | You get an alert two weeks before; press **Settings → Reconnect** |

## Costs and limits

- **GitHub Actions:** free in public repos. In a private repo the hourly sync uses about 720 of the 2,000 free minutes a month.
- **Only your playlists:** Spotify only lets apps read playlists you own or collaborate on, so other people's playlists can't be sources.
- **Timing:** GitHub may start scheduled runs a few minutes late.
- **Public repos:** GitHub pauses scheduled workflows after 60 days without activity. Re-enable it from the **Actions** tab, or use a private repo.

## Keeping your copy up to date

The dashboard is shared, so it updates by itself. Your repo's engine and workflows don't (template copies aren't linked to this repo). To bring them up to date, copy those folders from here; your `unions.json` and history aren't touched:

```bash
git clone https://github.com/<you>/<your-repo>.git && cd <your-repo>
git remote add upstream https://github.com/Milo18113/unions.git
git fetch upstream
git checkout upstream/main -- engine .github
git commit -m "Update Unions engine" && git push
```

## Troubleshooting

| You see | Do this |
|---|---|
| `INVALID_CLIENT: Invalid redirect URI` on Spotify | The Redirect URI in your Spotify app must be exactly `https://milo18113.github.io/unions/` |
| "Your token needs the Secrets permission" | Edit the token and set **Secrets** to *Read and write* |
| "This repo doesn't have the Unions sync workflow" | The repo wasn't created from the template; redo step 1 |
| "Spotify access expired" | **Settings → Reconnect** |
| A playlist is missing from the picker | It isn't yours. Spotify only lets apps read playlists you own or collaborate on |
| Syncs stopped | Check the **Actions** tab of your repo: scheduled workflows may be paused or disabled |

## Privacy and security

- The **GitHub token** is stored in your browser only and sent only to GitHub.
- The **Spotify token** for the hourly job is encrypted (AES-256-GCM) on your repo's `unions-state` branch; its key is a GitHub Actions secret that nobody can read back.
- The dashboard is a static page: it has no backend and talks only to GitHub, Spotify and (if you turn alerts on) ntfy.

## Repository layout

```
engine/            Python sync engine (stdlib + cryptography) and its tests
dashboard/         Vue 3 + Vite dashboard
.github/workflows/
  sync.yml         hourly sync
  pages.yml        deploys the dashboard to GitHub Pages when the DEPLOY_DASHBOARD variable is "true"
  ci.yml           tests and build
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
npm run dev   # http://127.0.0.1:5173 — add this exact URL as a Redirect URI in your Spotify app
```

To host your own copy of the dashboard, enable **GitHub Pages** (Source: *GitHub Actions*) and set the repository variable `DEPLOY_DASHBOARD` to `true`.

## License

[MIT](LICENSE)

Unions is an independent project and isn't affiliated with or endorsed by Spotify. Content provided by Spotify.
