"""HTTP boundary checks. Set SPOTIFY_TEST_EXPORT for a private real-data check."""
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile
import json
import os
import unittest

from spotify_tools.dashboard import Dashboard
from spotify_tools.dashboard_http import handler_for
from spotify_tools.history import read_history
from spotify_tools.windows import bounds


class LocalAppTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.path = Path(self.temporary.name)
        self.app = Dashboard(self.path, "UTC", 30)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(self.app))
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temporary.cleanup()

    def request(self, path, data=None, headers=None):
        request = Request(self.url + path, data=data, headers=headers or {})
        try:
            response = urlopen(request, timeout=180)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.read()

    def upload(self, content, origin=None, **headers):
        return self.request("/api/import", content, {
            "Origin": origin or self.url, "Content-Type": "application/zip", **headers})

    def test_empty_install_has_import_form_and_health(self):
        self.assertEqual(self.request("/health"), (200, b'{"status":"ok"}'))
        status, body = self.request("/api/meta")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["empty"])
        self.assertIn(b'id="import-history"', self.request("/")[1])
        status, body = self.request("/api/overview")
        self.assertEqual(status, 400)
        self.assertIn("Import", json.loads(body)["error"])

    def test_local_host_and_origin_are_required(self):
        self.assertEqual(self.request("/api/meta", headers={"Host": "external.example"})[0], 403)
        self.assertEqual(self.upload(b"invalid", origin="https://external.example")[0], 403)
        self.assertEqual(self.request("/api/import", b"invalid")[0], 403)
        self.assertFalse(list(self.path.iterdir()))

    def test_bad_zip_preserves_empty_install(self):
        self.assertEqual(self.upload(b"not a ZIP")[0], 400)
        self.assertEqual(self.upload(b"")[0], 400)
        self.assertEqual(self.upload(b"invalid", **{"Content-Length": str(513 * 1024 * 1024)})[0], 400)
        self.assertFalse(list(self.path.iterdir()))

    def test_wrong_export_and_broken_json_have_clear_errors(self):
        for name, data in [("StreamingHistory0.json", "[]"),
                           ("Streaming_History_Audio_0.json", "[]"),
                           ("Streaming_History_Audio_0.json", "[{"),
                           ("Streaming_History_Audio_0.json", '[{"endTime":"2026-01-01"}]')]:
            with self.subTest(name=name, data=data):
                output = BytesIO()
                with ZipFile(output, "w") as archive:
                    archive.writestr(name, data)
                status, body = self.upload(output.getvalue())
                self.assertEqual(status, 400)
                self.assertTrue(json.loads(body)["error"])
                self.assertFalse(list(self.path.iterdir()))

    def test_calendar_windows_include_dst_and_both_endpoints(self):
        for day, hours in [("2026-03-08", 23), ("2026-11-01", 25)]:
            start, end = bounds(start=day, end=day, zone="America/Los_Angeles")
            self.assertEqual((end - start).total_seconds(), hours * 3600)

    @unittest.skipUnless(os.environ.get("SPOTIFY_TEST_EXPORT"), "Set SPOTIFY_TEST_EXPORT to a real export; private data is never bundled.")
    def test_real_export_import_duplicate_and_failed_update(self):
        source = Path(os.environ["SPOTIFY_TEST_EXPORT"])
        content = source.read_bytes()
        expected = {(e["ended_at"], e["uri"], e["ms_played"]) for e in read_history(source)}
        with redirect_stdout(StringIO()):
            status, body = self.upload(content)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["added"], len(expected))
        self.assertEqual(json.loads(self.request("/api/meta")[1])["events"], len(expected))
        with redirect_stdout(StringIO()):
            self.assertEqual(json.loads(self.upload(content)[1])["added"], 0)
        self.assertEqual(self.upload(b"broken replacement")[0], 400)
        self.assertEqual((self.path / "latest-export.zip").read_bytes(), content)
        self.assertEqual({p.name for p in self.path.iterdir()}, {"history.sqlite3", "latest-export.zip"})
        self.assertEqual(source.read_bytes(), content)
        self.app = Dashboard(self.path, "UTC", 30)
        self.app.load()
        self.assertEqual(self.app.query("meta", ())["events"], len(expected))


if __name__ == "__main__":
    unittest.main()
