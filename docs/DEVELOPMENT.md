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
git tag v0.1.2
git push origin v0.1.2
```

Use a new version for each release. The image gets that version tag and `latest`. Check the workflow result before announcing a version. The repository and image are public. Never add private data or credentials. Package access settings are separate from repository visibility. See [GitHub's registry guide](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).

## Use the published image

Follow the [app setup](../README.md). The image opens the terminal menu by default. Compose starts the browser dashboard directly for background use and automated checks.

For source development, stop a background dashboard before starting the terminal menu. Use `docker compose run --rm --service-ports dashboard --interactive --no-browser`. The `--service-ports` option is required to reach the browser dashboard.

The public image needs no download login. It contains the app's Python source and dependencies. User history and credentials belong in the local data volume; they must never enter the build context.
