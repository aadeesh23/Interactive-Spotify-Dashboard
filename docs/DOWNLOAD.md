# Download and start

The app is public. No GitHub account or download token is needed. Start with the [setup steps](../README.md#first-use).

## If a step fails

| Problem | Action |
| --- | --- |
| `docker: command not found` | Install Docker Desktop. Open a new Terminal window. |
| Cannot connect to Docker, or `docker.sock` is missing | Open Docker Desktop. Complete its first-start setup. Repeat the README's readiness check. |
| The `docker` command exists, but Docker Desktop is not installed | Install and open Docker Desktop. The command alone cannot run the app. If you already use Colima, start that instead. |
| Download is denied | Check the image name against the README. If you saved an old registry login, run `docker logout ghcr.io` and retry. |
| The name `spotify` is already used | Run `docker start -ai spotify` instead of the first-use command. |
| The browser page does not open | Press Return twice in the app's terminal menu. Keep that Terminal window open. |
| Port 8765 is in use | Stop the other copy of the dashboard. Then start this one. |
| ZIP is rejected | Select Spotify's Extended streaming history ZIP, up to 512 MB. |
| Safari extracted the ZIP | In Finder, right-click the extracted history folder. Select **Compress**. Import that ZIP. |
| No model results | Select a longer date range. |

Keep Docker Desktop running while you use the app. Open it again after a restart. Installing Docker's command-line tool alone does not start the software that runs containers.

## Updates

To update your history, select a newer Spotify ZIP in the browser. Duplicate records are ignored. Your original download stays in place.

To update the app, quit its menu first. Then run:

```sh
docker pull ghcr.io/aadeesh23/interactive-spotify-dashboard:latest
docker rm spotify
docker run -it --name spotify -p 127.0.0.1:8765:8765 -v spotify-dashboard-data:/data ghcr.io/aadeesh23/interactive-spotify-dashboard:latest
```

These commands replace the app and keep its saved data. Do not delete the `spotify-dashboard-data` volume in Docker Desktop.

Dates use UTC by default. To select another timezone, add `-e SPOTIFY_TIMEZONE=America/New_York` before the image name in `docker run`. Use your own timezone.

## Start from downloaded source

Use this route if you already downloaded this repository. No GitHub login is needed.

1. Open Docker Desktop.
2. Download **Code → Download ZIP** from GitHub. Extract the project ZIP.
3. In Terminal, type `cd `, drag the project folder into Terminal, and press Return.
4. Run:

   ```sh
   docker compose run --build --rm --service-ports dashboard --interactive --no-browser
   ```

5. Press Return twice. Open http://localhost:8765. Import your Spotify history ZIP.

Run the same command next time. This route keeps data separately from the first-use command in the README. Choose one route and keep using it.

If you previously used `docker compose up -d`, run `docker compose down` before opening the terminal menu. This frees the browser port. It keeps the data. Do not add `-v`.

To run only the browser dashboard in the background, use `docker compose up --build -d`. Stop it with `docker compose down`.
