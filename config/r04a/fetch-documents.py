"""Owner-local capture of the bounded official document list."""

import datetime
import hashlib
import json
import subprocess
import time
from pathlib import Path

root = Path(".output/raw")
root.mkdir(parents=True, mode=0o700)
records = []
for source, url in json.loads(Path("config/r04a/doc-sources.json").read_text()).items():
    path = root / (source + ".raw")
    now = datetime.datetime.now(datetime.UTC).isoformat()
    result = subprocess.run(
        [
            "curl",
            "-sSL",
            "--max-redirs",
            "2",
            "--max-time",
            "12",
            "--max-filesize",
            "4000000",
            "-w",
            "%{http_code}\t%{content_type}",
            "-o",
            str(path),
            url,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    records.append(
        {
            "id": source,
            "url": url,
            "received": now,
            "http_content_type": result.stdout,
            "returncode": result.returncode,
            "error": result.stderr,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()
            if path.exists()
            else None,
        }
    )
    time.sleep(0.4)
(root / "retrieval.json").write_text(json.dumps(records, indent=2) + "\n")
