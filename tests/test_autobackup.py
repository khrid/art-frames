"""Fork: weekly automatic backups in <data>/backups."""

import io
import zipfile

from test_web import PASSWORD, auth, csrf

from art_frames.autobackup import WEEK, AutoBackups
from art_frames.web import create_app


class Clock:
    def __init__(self):
        self.now = 1_780_000_000.0

    def __call__(self):
        return self.now


def test_runs_weekly_and_keeps_the_newest(tmp_path):
    clock = Clock()
    backups = AutoBackups(tmp_path, lambda: b"zip", clock=clock, keep=3)
    assert backups.due()
    for _ in range(5):
        assert backups.run()
        assert not backups.due()
        clock.now += WEEK
    names = [item["name"] for item in backups.files()]
    assert len(names) == 3 and names == sorted(names, reverse=True)
    assert backups.file(names[0]).read_bytes() == b"zip"
    assert backups.file("../autobackup.json") is None


def test_a_failure_is_saved_not_raised(tmp_path):
    def broken():
        raise OSError("disk full")
    backups = AutoBackups(tmp_path, broken)
    assert backups.run() is None
    assert backups.view()["failed"]


def test_the_switch_and_the_override(tmp_path):
    backups = AutoBackups(tmp_path, lambda: b"")
    assert backups.enabled
    backups.set_enabled(False)
    assert not backups.enabled and not backups.due()
    forced = AutoBackups(tmp_path, lambda: b"", forced=True)
    assert forced.enabled


def test_the_server_page_saves_lists_and_downloads(tmp_path):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    client = app.test_client()
    token = csrf(client)
    done = client.post("/server/autobackup/run", headers=auth(), data={"csrf": token}, follow_redirects=True)
    assert done.status_code == 200
    name = app.extensions["autobackup"].files()[0]["name"]
    assert name in done.get_data(as_text=True)
    download = client.get(f"/server/autobackup/{name}", headers=auth())
    assert download.status_code == 200
    assert zipfile.ZipFile(io.BytesIO(download.data)).namelist()
    assert client.get("/server/autobackup/nope.zip", headers=auth()).status_code == 404
