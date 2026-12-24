import json
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "local" / "data" / "notebook" / "workspace.json"
ws = json.loads(p.read_text(encoding="utf-8"))
seen: set[str] = set()


def fix(nodes):
    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id", ""))
        if nid in seen:
            prefix = "nbf" if n.get("node_type") == "file" else "nbd"
            n["id"] = f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
            print("fixed", n.get("title"), "->", n["id"])
        seen.add(str(n.get("id")))
        fix(n.get("children") or [])


fix(ws.get("roots") or [])
p.write_text(json.dumps(ws, ensure_ascii=False, indent=2), encoding="utf-8")
print("done")
