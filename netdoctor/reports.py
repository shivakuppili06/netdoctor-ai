"""Allowlist the export, so secrets, process names, free text and raw targets stay local."""

import json
import math
from uuid import uuid4

from .diagnostics import GUIDES, EXTRA, NODES, UNITS, title


def sanitized(s, live):
    if s["node"] not in NODES or s["kind"] not in {*GUIDES, *EXTRA}:
        raise ValueError("Unrecognized lab report")
    if s["status"] not in ("declined", "verified", "pending", "healthy", "unverified", "review"):
        raise ValueError("Unrecognized state")
    report = {
        "mode": "docker" if live else "replay",
        "node": s["node"],
        "diagnosis": title(s["kind"]),
        "status": s["status"],
        "units": UNITS,
    }
    for field in ("before", "after"):
        if field in s:
            sample = s[field]
            report[field] = {
                k: v
                for k, v in sample.items()
                if k in UNITS and type(v) in (int, float) and math.isfinite(v)
            }
            if isinstance(sample.get("dns"), bool):
                report[field]["dns"] = sample["dns"]
    return json.dumps(report, indent=2).encode()


def upload(client, bucket, state, live):
    key = f"reports/{uuid4().hex}.json"
    client.put_object(
        Bucket=bucket,
        Key=key,
        Body=sanitized(state, live),
        ContentType="application/json",
        ServerSideEncryption="AES256",
    )
    return client.generate_presigned_url(
        "get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=300
    )
