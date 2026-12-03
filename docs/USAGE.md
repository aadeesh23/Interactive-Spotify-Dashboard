# User guide

## Explore your history

| Section | What it shows |
| --- | --- |
| Overview | Top songs, top artists, plays, and measured listening time. |
| Explore | Up to 12 song or artist timelines. Choose days, weeks, or months. |
| Steady favorites | Consistent listening compared with short spikes. |
| Sessions | Consecutive listening with a chosen maximum silence gap. |
| Song relationships | Shared sessions and distance within listening sequences. Create a local playlist draft. |
| Repeats and sequences | Dated repeat runs, daily bursts, transitions, and three- or four-song sequences. |
| Habits and taste | Time of day, weekdays, artist discovery, devices, and changes in artist mix. |
| Machine learning | Behavior groups, resurfacing candidates, unusual days, and next-song suggestions. |
| Song and artist maps | Groups based on shared listening sessions. Optional public genres can add context. |
| Evaluation | Historical tests and comparison methods. Small ranges may have too few records. |
| Rediscovery | Earlier favorites with no recorded play in the selected exclusion period. |

Start and end dates are inclusive. The timeline can show plays, hours, skips, or share of listening. Models use the selected date range. Discovery also checks earlier saved records.

## Data and privacy

The browser sends the selected ZIP to the app on your computer. The app keeps a database and one current export. A failed upload does not replace the current export. Older exports can add records, but do not replace a newer managed ZIP. Files above 512 MB can be imported with the native Python command below.

Ordinary dashboard views use local files. Public context fetches send artist names and article requests to Wikidata and Wikimedia. Wikipedia pageviews measure article interest, not Spotify listeners. Optional Spotify actions contact Spotify.

No private history, tokens, listener labels, IP mappings, or trained personal models are included. If people share an account, their listening is combined. Song identity matching joins alternate releases; it does not identify people.

Only music records with Spotify track URIs are imported. Podcasts and local files are excluded. Qualifying plays default to 30 seconds. Listening time can include shorter plays. Missing history is not assumed to be silence. Skip fields vary across export years.

Clusters describe listening behavior, not verified sound similarity. Model tests do not guarantee future predictions. Exact historical analysis needs the export. Spotify's recent-play API can have gaps and does not provide measured listening duration.

## Back up your data

Quit the app's menu first. Then run these commands:

```sh
docker cp spotify:/data ./spotify-backup
docker start -ai spotify
```

Keep the backup private. It can contain listening records and optional login credentials. Move it outside the project folder. Do not commit it to Git. Re-importing your original ZIP also restores export records, but not later API syncs or saved playlist indexes.

## Optional Spotify connection

This enables current rankings, recent-play sync, and playlist creation. It is not required for the dashboard or local playlist drafts.

1. Create your own app at the [Spotify developer dashboard](https://developer.spotify.com/dashboard). Select Web API if asked. Development Mode currently requires the app owner to have [Spotify Premium](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide).
2. Save `http://127.0.0.1:8888/callback` as the app's Redirect URI. Spotify requires an [explicit loopback address](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri).
3. Copy `spotify-config.example.json` to `.spotify-config.json`. Enter your Client ID and Client Secret. Keep the redirect value as supplied.
4. Leave the app running. In a second Terminal window, copy the settings into its saved data:

   ```sh
   docker exec -i spotify sh -c 'umask 077; cat > /data/.spotify-config.json' < .spotify-config.json
   ```

5. Test the connection without creating a playlist:

   ```sh
   docker exec -it spotify python monthly_top.py --time-range short_term --limit 10 --dry-run
   ```

Open the authorization link printed in Terminal. Approve access with your own Spotify account. Paste the full redirected address into Terminal when asked. The callback page can show a connection error; copy its address anyway. Keep that address private.

Do not share `.spotify-config.json` or `.spotify-token-cache`. If access is denied, check the app's user access list and Premium status.

Use the terminal menu to choose another tool. Option 4 syncs recent plays. Options 2, 7, and 8 can create playlists after a prompt. Direct playlist commands without `--dry-run` can create playlists without a prompt.

## Calendar-month playlists

Each playlist has up to 50 songs, ranked by measured listening time. Names use the month and year. Empty months are skipped. The default range covers your saved history, including a partial current month if present.

Preview full months before creating playlists:

```sh
docker exec -it spotify python monthly_top.py --monthly-playlists --start 2026-01-01 --end 2026-11-30 --dry-run
```

Use your own dates. Replace `--dry-run` with `--interactive` to preview and then answer the creation prompt. The app keeps an index to resume interrupted creation. Spotify playlist folders must be arranged in Spotify itself.

These commands use the `spotify` app from the README. Leave it running while you use `docker exec`. To copy saved reports to your computer, run `docker cp spotify:/data/analysis ./spotify-reports`.

## Run without Docker

Install Python 3.13. In the project folder, run:

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python monthly_top.py
```

Press Return twice. Select your ZIP in the browser. Native data is stored in `~/Downloads/Spotify History`, separate from Docker's data. Use `--timezone America/New_York` to change the timezone. Use `--port 0` to select a free port.

For a large ZIP or an extracted export folder:

```sh
python monthly_top.py --import-history '/full/path/to/history.zip'
```

The native terminal importer moves the selected ZIP to Trash after a successful import. The browser importer leaves your original download in place. Both keep the merged database and a current export.

Run `python monthly_top.py --help` for reports, evaluation, date windows, and other commands. Native macOS can use `--install-updater` for a 15-minute recent-play sync. This macOS service is not available inside Docker.
