FROM python:3.13-slim-bookworm
LABEL org.opencontainers.image.source="https://github.com/aadeesh23/Interactive-Spotify-Dashboard"
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    SPOTIFY_HISTORY_DIR=/data SPOTIFY_CONFIG_DIR=/data \
    SPOTIFY_BIND_ADDRESS=0.0.0.0 SPOTIFY_OPEN_BROWSER=0 MPLCONFIGDIR=/tmp/matplotlib
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 1000 --create-home listener \
    && mkdir /data && chown listener:listener /data
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY monthly_top.py ./
COPY spotify_tools/ ./spotify_tools/
USER listener
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8765/health', timeout=3)"
ENTRYPOINT ["python", "monthly_top.py"]
CMD ["--dashboard", "--all-time", "--no-browser"]
