"""The part of install.sh that deletes, run on a pretend Mac in a temporary folder."""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = (Path(__file__).parent.parent / "install.sh").read_text(encoding="utf-8")
OURS = "io.github.lucaslucas198.chess-recorder"
TOOLS = {
    "PlistBuddy": '[ -f "$3" ] && cat "$3"',
    # everything below "usb" is on another disk
    "stat": '[ -e "$3" ] || exit 1; cd "$(dirname "$3")"; case $(pwd -P) in */usb*) echo 2;; *) echo 1;; esac',
    "mdfind": 'cat "$(dirname "$0")/../found"',
}
pytestmark = pytest.mark.skipif(os.name == "nt", reason="for Macs")


def app(path, name=OURS):
    (path / "Contents").mkdir(parents=True)
    (path / "Contents" / "Info.plist").write_text(name)
    return path


def remove(root, found=(), **tools):
    """Runs remove_other_copies as install.sh does. `found` is what Spotlight finds."""
    (root / "found").write_text("".join(f"{path}\n" for path in found))
    (root / "tools").mkdir()
    for name, text in {**TOOLS, **tools}.items():
        (root / "tools" / name).write_text(f"#!/bin/bash\n{text}\n")
        (root / "tools" / name).chmod(0o755)
    call = next(line for line in SCRIPT.splitlines() if 'remove_other_copies "' in line)
    script = (SCRIPT[:SCRIPT.index("main() {")]
              .replace("/usr/libexec/PlistBuddy", "PlistBuddy").replace("/usr/bin/stat", "stat")
              .replace("ls -d /Applications/", 'ls -d "$ROOT"/Applications/'))
    script += f'app="$ROOT/Applications/Chess Recorder.app"\n{call}\necho finished\n'
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env={
        "HOME": str(root / "home"), "ROOT": str(root), "PATH": f"{root / 'tools'}:/usr/bin:/bin"})
    assert done.returncode == 0 and done.stdout.endswith("finished\n"), done.stderr
    return done.stdout


def test_only_other_copies_go(tmp_path):
    new = app(tmp_path / "Applications" / "Chess Recorder.app")
    (new.parent / "Link.app").symlink_to(new)
    copies = [app(new.parent / "Old  one.app"), app(tmp_path / "home" / "Applications" / "Chess Recorder.app"),
              app(tmp_path / "home" / "it's $HOME *" / "Chess Recorder.app")]
    others = [new, app(new.parent / "Else.app", "com.else"), app(new.parent / "Beta.app", OURS + ".beta"),
              app(tmp_path / "usb" / "Chess Recorder.app"), app(tmp_path / "home" / "a folder")]
    (new.parent / "Empty.app").mkdir()
    remove(tmp_path, [*copies, *others, "", tmp_path / "gone.app"])
    assert not any(path.exists() for path in copies)
    assert all(path.exists() for path in others)
    assert (new.parent / "Link.app").exists() and (new.parent / "Empty.app").exists()


def test_a_link_to_another_disk_is_not_followed(tmp_path):
    app(tmp_path / "Applications" / "Chess Recorder.app")
    there = app(tmp_path / "usb" / "Apps" / "Chess Recorder.app")
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "Applications").symlink_to(there.parent)
    remove(tmp_path)
    assert there.exists()


@pytest.mark.parametrize("tools", [{"mdfind": "exit 127"}, {"stat": "exit 1"}, {"sort": "exit 2"}, {"rm": "exit 1"}])
def test_trouble_does_not_stop_the_install(tmp_path, tools):
    new = app(tmp_path / "Applications" / "Chess Recorder.app")
    old = app(new.parent / "Old.app")
    remove(tmp_path, **tools)
    assert new.exists() and old.exists() == ("mdfind" not in tools)
