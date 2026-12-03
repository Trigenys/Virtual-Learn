"""Read-only public OIDC discovery; no credentials or token issuance.
Unavailable endpoint is reported, not treated as successful integration.
"""
import json
import sys
from pathlib import Path
from oidc_keys import OIDCKeys
report={'issuer':'https://auth.trigenys.com','scope':'public discovery only','production_client_qualified':False}
try:
    keys=OIDCKeys(report['issuer']);keys.refresh()
    report.update(status='DISCOVERY_VERIFIED',accepted_public_keys=len(keys.keys))
except Exception as e:
    report.update(status='UNAVAILABLE_OR_UNSUPPORTED',reason=type(e).__name__)
print(json.dumps(report))
Path(sys.argv[1]).write_text(json.dumps(report,indent=2)+'\n')
