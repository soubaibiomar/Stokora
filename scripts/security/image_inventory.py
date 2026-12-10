"""Print {path: sha256} for JVM classpath files and STOKORA provenance files of the image it runs in."""
import hashlib, json, sys
from pathlib import Path
out = {}
for d in sys.argv[1:] or ["/opt/spark/jars", "/opt/bronze-jars", "/opt/kafka-jars"]:
    p = Path(d)
    if p.is_dir():
        for f in sorted(p.iterdir()):
            if f.is_file():
                out[str(f)] = hashlib.sha256(f.read_bytes()).hexdigest()
print(json.dumps(out))
