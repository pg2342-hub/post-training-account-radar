"""Placeholder; replaced once the first real run is in."""
import json, pathlib
d = json.loads(pathlib.Path("data/radar.json").read_text())
pathlib.Path("docs").mkdir(exist_ok=True)
pathlib.Path("docs/index.html").write_text("<!doctype html><title>radar</title><pre>" + json.dumps(d["counts"]) + "</pre>")
