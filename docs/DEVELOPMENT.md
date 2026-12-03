# Developer guide

## Code layout

| Path | Responsibility |
| --- | --- |
| `monthly_top.py`, `spotify_tools/cli.py` | Commands and terminal prompts. |
| `spotify_tools/history.py` | Read exports, remove duplicates, and store records in SQLite. |
| `spotify_tools/dashboard.py`, `dashboard_http.py` | Local HTTP service, date queries, cache, and ZIP import. |
| `spotify_tools/web/` | Browser interface. Plotly is served locally. No Node build is needed. |
| Other `spotify_tools/` modules | Statistics, sessions, relationships, models, reports, and Spotify actions. |
| `tests/` | HTTP failure checks and optional real-export validation. Excluded from the container. |

Python 3.13 is the runtime. Direct dependencies are pinned in `requirements.txt`. The container uses the official Python base and runs as a non-root user. Compose publishes the port on `127.0.0.1` only. A named volume holds data outside the image. The build context includes only runtime source and requirements.

## Test a change

In an activated Python environment, run:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
docker compose up --build -d --wait
curl --fail http://localhost:8765/health
```

The default tests need no account or history. To test import and duplicate handling with your own real export:

```sh
SPOTIFY_TEST_EXPORT='/full/path/to/history.zip' python -m unittest discover -s tests -v
```

The real-data test uses temporary local storage and leaves the source ZIP intact. Never add personal exports or generated reports to the repository. Then test import, date filters, charts, and a model in the browser. Use actual history for that check.

## Build and publish an image

GitHub Actions tests pushes and pull requests. A `v*` tag runs those checks, then publishes `linux/arm64` and `linux/amd64` images to GitHub Container Registry. The workflow uses its GitHub token; no saved personal token is required.

After the checks pass, maintainers can publish a release:

```sh
git tag v0.1.0
git push origin v0.1.0
```

Use a new version for each release. The image gets that version tag and `latest`. Check the workflow result before announcing a version. Keep the GitHub package private. Its access settings are separate from repository visibility. See [GitHub's registry guide](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).

## Use the private image

This route skips a source build. You need package access and a GitHub personal access token (classic) with `read:packages`. Sign in without putting the token in a command argument:

```sh
docker login ghcr.io -u YOUR_GITHUB_USERNAME
```

Paste the token at the password prompt. Then start the image:

```sh
docker run -d --name spotify-dashboard -p 127.0.0.1:8765:8765 -v spotify-dashboard-data:/data -e SPOTIFY_TIMEZONE=UTC ghcr.io/aadeesh23/interactive-spotify-dashboard:v0.1.0
```

Open http://localhost:8765 and import your ZIP. Use `docker stop spotify-dashboard` and `docker start spotify-dashboard` later. This command uses a different data volume from Compose. Choose one route and keep using it.

Private images need authentication. Public images can be pulled without GitHub login, but changing visibility is a separate owner action.
