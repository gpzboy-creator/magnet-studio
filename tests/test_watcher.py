"""Hot Folder watcher: renamed-in files, one report per file, half-written images wait."""
import os
import threading
import time
from pathlib import Path

from PIL import Image

from magnetstudio.core import watcher as w


def _jpeg(path: Path, size=(1600, 1200)) -> bytes:
    Image.new("RGB", size, (120, 40, 200)).save(path, "JPEG", quality=92)
    return path.read_bytes()


def _collect(folder: Path):
    got, lock = [], threading.Lock()
    fw = w.FolderWatcher(folder, lambda p: (lock.acquire(), got.append(p.name), lock.release()))
    fw.start()
    return fw, got


def _until(cond, secs=8.0):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


def test_created_and_renamed_in_files_are_reported_once(tmp_path):
    hot = tmp_path / "hot"
    hot.mkdir()
    fw, got = _collect(hot)
    try:
        _jpeg(hot / "direct.jpg")
        part = hot / "transfer.jpg.part"                  # a transfer tool: temp name, then rename
        _jpeg(part)
        os.replace(part, hot / "renamed.jpg")
        outside = tmp_path / "outside.jpg"                # moved in from another folder
        _jpeg(outside)
        os.replace(outside, hot / "moved_in.jpg")
        assert _until(lambda: {"direct.jpg", "renamed.jpg", "moved_in.jpg"} <= set(got)), got
        time.sleep(0.8)
        assert sorted(got) == ["direct.jpg", "moved_in.jpg", "renamed.jpg"], f"each once: {got}"
    finally:
        fw.stop()


def test_half_written_image_waits_until_complete(tmp_path):
    src = tmp_path / "src.jpg"
    data = _jpeg(src, (2400, 1800))
    target = tmp_path / "slow.jpg"
    target.write_bytes(data[: len(data) // 2])            # copy paused halfway
    done = []

    def finish():
        time.sleep(1.2)                                   # longer than one 0.3 s size check
        target.write_bytes(data)
    t = threading.Thread(target=finish)
    t.start()
    t0 = time.time()
    assert w._wait_until_ready(target, timeout=10)
    done.append(time.time() - t0)
    t.join()
    assert done[0] >= 1.0, "must not report the half-written file"
    with Image.open(target) as im:
        im.load()


def test_vanished_file_is_not_reported(tmp_path):
    assert w._wait_until_ready(tmp_path / "gone.jpg", timeout=1) is False


def test_safety_net_finds_files_without_a_notification(tmp_path):
    """Lost notifications (many files at once on Windows, network drives): the periodic check reports
    them – once. Files already in the folder when watching starts are never reported."""
    hot = tmp_path / "hot"
    hot.mkdir()
    _jpeg(hot / "old.jpg")                                    # there before start → not printed
    got = []
    fw = w.FolderWatcher(hot, lambda p: got.append(p.name))
    fw.start()
    try:
        fw._observer.stop()                                   # notifications lost from here on
        fw._observer.join(5)
        _jpeg(hot / "missed.jpg")
        assert fw.sweep() == 1 and got == ["missed.jpg"]
        assert fw._healthy(), "the dead watcher was started again"
        assert fw.sweep() == 0 and got == ["missed.jpg"], "once"
        _jpeg(hot / "later.jpg")                              # the restarted watcher hears it
        assert _until(lambda: "later.jpg" in got)
        assert "old.jpg" not in got
    finally:
        fw.stop()


def test_folder_away_and_back(tmp_path):
    """A USB drive / network share disappears for a while: status False, then True; photos that arrived
    when it came back are picked up."""
    import shutil
    hot = tmp_path / "hot"
    hot.mkdir()
    got, status = [], []
    fw = w.FolderWatcher(hot, lambda p: got.append(p.name), on_status=status.append)
    fw.start()
    try:
        shutil.rmtree(hot)
        fw.sweep()
        assert status == [False]
        hot.mkdir()
        _jpeg(hot / "after.jpg")
        fw.sweep()
        assert status == [False, True]
        assert _until(lambda: "after.jpg" in got) and got.count("after.jpg") == 1
        assert fw._healthy()
    finally:
        fw.stop()
