"""Print the measured runtime fingerprint of the container it runs in (used to record an approval)."""
import json

from pipelines.security.runtime_clearance import measure_runtime

print(json.dumps(measure_runtime()))
