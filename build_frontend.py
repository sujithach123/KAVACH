"""Embed the existing simulation output into the offline-ready frontend."""

from pathlib import Path
import json

root = Path(__file__).resolve().parent
model = json.loads((root.parent / "results" / "model.json").read_text(encoding="utf-8"))
template = (root / "index.template.html").read_text(encoding="utf-8")
(root / "index.html").write_text(
    template.replace("__MODEL_DATA__", json.dumps(model).replace("</", "<\\/")),
    encoding="utf-8",
)
print("Built frontend/index.html")
