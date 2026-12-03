# Interactive Spotify Dashboard

Explore your Spotify history on your computer. Compare songs and artists over time. Find repeat runs, listening sessions, steady favorites, taste changes, and songs to rediscover. Run local clustering and prediction tests.

The dashboard keeps your listening records on your computer. It does not need Spotify API keys. Python and its libraries run inside the container.

## Start on a Mac

1. Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/). Choose the version for your Mac. Open Docker Desktop and wait until it is ready.
2. Request **Extended streaming history** from [Spotify](https://www.spotify.com/account/privacy/). Download the ZIP when it is ready. Keep it compressed. The Account data package is not the required export.
3. On this GitHub page, select **Code → Download ZIP**. Extract the project ZIP. This repository is private, so you need access first.
4. Open Terminal. Type `cd `, drag the extracted project folder into Terminal, and press Return.
5. Run:

   ```sh
   docker compose up --build -d
   ```

6. Open **http://localhost:8765**. Select your Spotify history ZIP. Click **Import history**.

The first build downloads the required software. It can take several minutes. Later starts are faster. Apple Silicon and Intel Macs use the same commands.

## Use the dashboard

Choose start and end dates. Click **Apply range**. Use the side menu to select a section.

Click a song or artist to compare its timeline. Tables support sorting and CSV export. Charts support zoom and image export. Run the ML sections when needed; they take longer than the basic charts.

Dates use **UTC** by default. To change the timezone or port, copy `.env.example` to `.env`. Edit its values, then run the start command again. For example, set `TIMEZONE=America/New_York`.

## Stop, restart, and update

| Task | Command |
| --- | --- |
| Stop | `docker compose down` |
| Start again | `docker compose up -d` |
| Show logs | `docker compose logs --tail 50` |
| Open the terminal menu | `docker compose run --rm dashboard --interactive` |

Your history stays in a Docker volume when you stop or rebuild the app. Do not use `docker compose down -v`; it deletes that volume. Select a newer Spotify ZIP in the browser to update your history. Duplicate records are ignored. Your original download stays in place.

For a code update, replace the source files in the same project folder and run `docker compose up --build -d`. If you use Git, run `git pull` first.

## More options

- [User guide](docs/USAGE.md): features, backups, data limits, Python setup, and optional Spotify login.
- [Developer guide](docs/DEVELOPMENT.md): code layout, tests, and private container images.
- [Download a ready-built image](docs/DEVELOPMENT.md#use-the-private-image): skips the local build. Private images require GitHub registry access.

The repository and registry image are private. Source downloads need repository access. Registry downloads also need package access. The source-build steps above avoid a separate registry login.

## If a step fails

| Message or symptom | Action |
| --- | --- |
| `docker: command not found` | Install Docker Desktop. Open a new Terminal window. |
| Cannot connect to Docker | Open Docker Desktop and wait until it is ready. |
| Page does not open | Check the logs. Wait for the first build to finish. |
| Port is in use | Set `PORT=8766` in `.env`. Restart. Open `http://localhost:8766`. |
| ZIP is rejected | Use Spotify's Extended streaming history ZIP, up to 512 MB. |
| No model results | Select a longer date range. Some models need more listening records. |

This is a local personal tool. The port is bound to this computer. It is not an official Spotify product.
