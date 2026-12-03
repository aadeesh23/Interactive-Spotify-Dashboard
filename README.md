# Interactive Spotify Dashboard

Run the app on your computer. Use the terminal menu or explore your listening history in a browser.

Docker supplies Python and the required software. You do not need to install them yourself.

## First use

1. Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/). Open it and keep it running. In Terminal, check that it is ready:

   ```sh
   docker info >/dev/null && echo "Docker is ready."
   ```

   Continue when you see **Docker is ready.** If you see a connection error, finish opening Docker Desktop and try again. [More help](docs/DOWNLOAD.md#if-a-step-fails).

2. Download your **Extended streaming history** from [Spotify](https://www.spotify.com/account/privacy/). Keep the ZIP file.
3. Open Terminal. Paste this command and press Return:

   ```sh
   docker run -it --name spotify -p 127.0.0.1:8765:8765 -v spotify-dashboard-data:/data ghcr.io/aadeesh23/interactive-spotify-dashboard:v0.1.1
   ```

4. Wait for the download. When the menu appears, press **Return twice**.
5. Open **http://localhost:8765**. Select your history ZIP. Click **Import history**.

No GitHub login is needed. You do not need to download this repository or build the app.

## Next time

Open Docker Desktop. Wait until it is ready, using the check above if needed. In Terminal, run:

```sh
docker start -ai spotify
```

Press **Return twice** to open the dashboard. Your saved history is still there.

## Use the app

In the browser, select dates and click **Apply range**. Use the side menu to select a chart or analysis.

In Terminal, enter an option number to use another tool. Press **Control+C** to stop the dashboard and return to the menu. Enter **0** to quit.

Your listening history stays on your computer. Spotify login is only needed for optional online tools.

[Help, updates, and other ways to start](docs/DOWNLOAD.md) · [Features and data notes](docs/USAGE.md) · [Developer guide](docs/DEVELOPMENT.md)
