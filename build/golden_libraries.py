"""Plans the installer's last edits of macOS 27's Intel libraries and prints them. Nothing is written.

  golden_libraries.py SOURCE LIBRARIES CARRIER
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import codeid_carrier  # noqa: E402
import prespecialization  # noqa: E402

libraries, carrier = Path(sys.argv[2]), Path(sys.argv[3])
_, summary = codeid_carrier.plan_cache_family(libraries, carrier)
print('program identity:', json.dumps(summary))
print('Swift metadata:', {path.name: len(edits) for path, edits in prespecialization.plan_cache_family(libraries).items()})
