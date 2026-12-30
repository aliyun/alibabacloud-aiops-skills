# /// script
# requires-python = ">=3.6"
# dependencies = []
# ///
"""Check the final OOS Parameters file for a single-instance public extension install."""
import argparse
import json
from pathlib import Path
import re


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate parameter key: {key}")
        obj[key] = value
    return obj


def check(path, region, instance):
    if not re.fullmatch(r"[a-z][a-z0-9-]+", region) or not re.fullmatch(r"i-[a-z0-9]+", instance):
        raise ValueError("Provide the requested region and instance ID")
    params = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    expected = {"Type": "ResourceIds", "ResourceIds": [instance], "RegionId": region}
    if (not isinstance(params, dict) or params.get("regionId") != region
            or params.get("targets") != expected or params.get("orderId", "") != ""):
        raise ValueError("The submitted parameters do not select only the requested ECS instance")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parameters", type=Path)
    parser.add_argument("region")
    parser.add_argument("instance")
    args = parser.parse_args()
    try:
        check(args.parameters, args.region, args.instance)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
