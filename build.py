"""Build and verify an install-only ZIP without local state, logs or test fixtures."""
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
component = root / "custom_components" / "route_watch"
manifest = json.loads((component / "manifest.json").read_text(encoding="utf-8"))
files = """__init__.py analytics.py config_flow.py journal.py monitor.py probe.py repair.py runtime.py priority.py watch.py brand/icon.png
sensor.py panel.js manifest.json strings.json translations/en.json translations/ru.json""".split()
archive = root / f"route-watch-{manifest['version']}.zip"
with ZipFile(archive, "w", ZIP_DEFLATED) as out:
    for name in files:
        path = component / name
        source = path.read_text(encoding="utf-8") if path.suffix != ".png" else None
        if name.endswith(".py"):
            compile(source, name, "exec")
        if name.endswith(".json"):
            json.loads(source)
        out.write(path, path.relative_to(root).as_posix())
with ZipFile(archive) as check:
    assert check.testzip() is None
    assert len(check.namelist()) == len(files)
    for name in check.namelist():
        assert check.read(name) == (root / name).read_bytes()
print(archive.name, len(files), "files OK")
