#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Region-aware read-only instance lookup shared by the three SWAS packs.

Resolution order: explicit/cached region hint -> ListRegions + per-region ListInstances scan.
No blind default region, read-only API calls only, no credential handling.
"""
import concurrent.futures
import json
import os
import time

MAX_SCAN_REGIONS = max(1, int(os.environ.get("SWAS_REGION_SCAN_LIMIT", "20")))
SCAN_TIMEOUT = max(1.0, float(os.environ.get("SWAS_REGION_SCAN_TIMEOUT", "20")))
SCAN_WORKERS = max(1, min(4, int(os.environ.get("SWAS_REGION_SCAN_WORKERS", "4"))))

_AUTH_RE = ("forbidden", "unauthor", "permission", "credential", "accesskey",
            "access key", "signature", "not authorized", "invalidaccesskeyid")


def _is_auth_error(msg):
    low = str(msg or "").lower()
    return any(t in low for t in _AUTH_RE)


def list_regions(client):
    """Return {ok, regions, error}; cached per client."""
    cached = getattr(client, "_regions_cache", None)
    if cached is not None:
        return cached
    try:
        data = client.run("ListRegions", {}, region="")
    except Exception as e:  # pragma: no cover - fail-closed for unexpected client errors
        res = {"ok": False, "regions": [], "error": "%s: %s" % (type(e).__name__, str(e)[:120])}
    else:
        if not isinstance(data, dict) or data.get("_error"):
            err = data.get("_error") if isinstance(data, dict) else "invalid ListRegions response"
            res = {"ok": False, "regions": [], "error": str(err)[:160]}
        else:
            regions = []
            for row in data.get("Regions") or []:
                if isinstance(row, dict):
                    rid = str(row.get("RegionId") or "").strip()
                    if rid and rid not in regions:
                        regions.append(rid)
            res = {"ok": bool(regions), "regions": regions,
                   "error": "" if regions else "empty RegionId list"}
    try:
        client._regions_cache = res
    except Exception:
        pass
    return res


def _match_instance(data, iid, public_ip):
    if not isinstance(data, dict):
        return None
    for row in data.get("Instances") or []:
        if not isinstance(row, dict):
            continue
        if iid and row.get("InstanceId") == iid:
            return row
        if public_ip:
            ips = [row.get("PublicIpAddress")] + list(row.get("PublicIpAddresses") or [])
            if public_ip in ips:
                return row
    return None


def _remember(client, key, region, rec):
    try:
        cache = getattr(client, "_instance_regions", None)
        if not isinstance(cache, dict):
            cache = {}
            client._instance_regions = cache
        if region:
            cache[key] = region
            client.region = region
        hist = getattr(client, "region_resolutions", None)
        if not isinstance(hist, list):
            hist = []
            client.region_resolutions = hist
        hist.append(rec)
        client.last_region_resolution = rec
    except Exception:
        pass


def find_instance(client, iid=None, public_ip=None, region=None, params=None):
    """Locate one instance by id or public IP, resolving its region read-only.

    Returns {instance, region, resolution, attempts, errors, error}.
    """
    iid = str(iid or "").strip()
    public_ip = str(public_ip or "").strip()
    key = iid or public_ip
    rec = {"id_kind": "instance_id" if iid else ("public_ip" if public_ip else ""),
           "resolution": "no_identifier", "attempts": 0, "regions_tried": [],
           "region": None, "error": ""}
    if not key:
        _remember(client, "", None, rec)
        return {"instance": None, "region": None, "resolution": "no_identifier",
                "attempts": 0, "errors": [], "error": ""}
    query = dict(params or {})
    if iid:
        query["InstanceIds"] = json.dumps([iid])
    else:
        query["PublicIpAddresses"] = json.dumps([public_ip])

    tried, errors = [], []
    hint = str(region or "").strip()
    cache = getattr(client, "_instance_regions", None)
    cached_region = cache.get(key) if isinstance(cache, dict) else None
    first = []
    for r in (hint, cached_region):
        if r and r not in first:
            first.append(r)

    def probe(r):
        d = client.run("ListInstances", query, region=r)
        tried.append(r)
        if not isinstance(d, dict):
            errors.append({"region": r, "error": "invalid response"})
            return None
        if d.get("_error"):
            errors.append({"region": r, "error": str(d.get("_error"))[:160]})
            return None
        return _match_instance(d, iid, public_ip)

    for r in first:
        err_before = len(errors)
        me = probe(r)
        if me is not None:
            rec.update(resolution="cache" if r == cached_region and r != hint else "hint",
                       attempts=len(tried), regions_tried=list(tried), region=r)
            _remember(client, key, r, rec)
            return {"instance": me, "region": r, "resolution": rec["resolution"],
                    "attempts": len(tried), "errors": errors, "error": ""}
        if errors and _is_auth_error(errors[-1].get("error")):
            rec.update(resolution="api_error", attempts=len(tried),
                       regions_tried=list(tried), error=errors[-1]["error"])
            _remember(client, key, None, rec)
            return {"instance": None, "region": None, "resolution": "api_error",
                    "attempts": len(tried), "errors": errors, "error": rec["error"]}
        # An explicit region hint is authoritative: if that region answers cleanly
        # without the instance, do not fan out across every region.
        if r == hint and len(errors) == err_before:
            rec.update(resolution="not_found", attempts=len(tried), regions_tried=list(tried),
                       region=r)
            try:
                client.region = r
            except Exception:
                pass
            _remember(client, key, None, rec)
            rec["region"] = r
            return {"instance": None, "region": r, "resolution": "not_found",
                    "attempts": len(tried), "errors": errors, "error": ""}

    rr = list_regions(client)
    if not rr.get("ok"):
        if errors:
            res, err = "api_error", errors[-1].get("error") or rr.get("error") or ""
        else:
            res, err = "region_list_error", rr.get("error") or "ListRegions failed"
        rec.update(resolution=res, attempts=len(tried), regions_tried=list(tried), error=err)
        _remember(client, key, None, rec)
        return {"instance": None, "region": None, "resolution": res,
                "attempts": len(tried), "errors": errors, "error": err}

    candidates = [r for r in rr.get("regions") or [] if r not in tried]
    truncated = len(candidates) > MAX_SCAN_REGIONS
    candidates = candidates[:MAX_SCAN_REGIONS]
    found = {"me": None, "region": None}
    deadline = time.monotonic() + SCAN_TIMEOUT
    auth_stop = False
    if candidates:
        workers = min(SCAN_WORKERS, len(candidates))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(probe, r): r for r in candidates}
            try:
                for fu in concurrent.futures.as_completed(futs, timeout=max(0.1, deadline - time.monotonic())):
                    try:
                        me = fu.result()
                    except Exception as e:
                        errors.append({"region": futs.get(fu), "error": str(e)[:160]})
                        continue
                    if me is not None and found["me"] is None:
                        found = {"me": me, "region": futs.get(fu)}
                        break
                    if errors and _is_auth_error(errors[-1].get("error")):
                        auth_stop = True
                        break
            except concurrent.futures.TimeoutError:
                rec["timeout"] = True
            finally:
                for f in futs:
                    f.cancel()

    if found["me"] is not None:
        rec.update(resolution="scan_hit", attempts=len(tried), regions_tried=list(tried),
                   region=found["region"], truncated=truncated)
        _remember(client, key, found["region"], rec)
        return {"instance": found["me"], "region": found["region"], "resolution": "scan_hit",
                "attempts": len(tried), "errors": errors, "error": ""}

    if auth_stop:
        res = "api_error"
        err = errors[-1]["error"] if errors else "authorization error"
    elif rec.get("timeout"):
        res, err = "not_found_timeout", "region scan timeout"
    elif truncated:
        res, err = "not_found_truncated", "region scan limit reached"
    elif tried and len(errors) >= len(tried):
        res, err = "api_error", errors[0]["error"] if errors else "all region probes failed"
    else:
        res, err = "not_found", ""
    rec.update(resolution=res, attempts=len(tried), regions_tried=list(tried),
               error=err, truncated=truncated)
    _remember(client, key, None, rec)
    return {"instance": None, "region": None, "resolution": res,
            "attempts": len(tried), "errors": errors, "error": err}


def failure_reason(res):
    """Customer-safe explanation for a failed lookup (no internal terms)."""
    res = res or {}
    resolution = res.get("resolution")
    if resolution == "no_identifier":
        return "未提供实例 ID 或公网 IP"
    if resolution == "api_error":
        return "当前只读凭证无法查询实例信息（接口或权限异常）"
    if resolution == "region_list_error":
        return "暂时无法获取可用地域列表，无法定位实例"
    if resolution in ("not_found_truncated", "not_found_timeout"):
        return "已扫描部分地域仍未找到该实例，请补充实例所在地域后重试"
    return "当前凭证账号在已扫描地域未找到该实例（可能不属于当前账号、地域或实例 ID 有误、或实例已释放）"


def selfcheck():
    class Fake:
        def __init__(self, worlds, regions=("cn-hangzhou", "cn-shanghai", "cn-beijing")):
            self.worlds = worlds
            self.regions = regions
            self.calls = []
            self.region = ""
            self.errors = []
        def run(self, action, params=None, region=None, **kw):
            self.calls.append((action, params or {}, region))
            if action == "ListRegions":
                return {"Regions": [{"RegionId": x} for x in self.regions]}
            if action == "ListInstances":
                r = region or self.region
                rows = self.worlds.get(r) or []
                iids = json.loads((params or {}).get("InstanceIds") or "[]")
                return {"Instances": [x for x in rows if not iids or x.get("InstanceId") in iids]}
            return {"_error": "unexpected"}

    iid = "a" * 32
    f = Fake({"cn-hangzhou": [{"InstanceId": iid, "Status": "Running"}]})
    r = find_instance(f, iid=iid, region="cn-hangzhou")
    assert r["instance"] and r["resolution"] == "hint" and r["attempts"] == 1
    assert f.calls[-1][0] == "ListInstances" and f.calls[-1][2] == "cn-hangzhou"
    assert f.region == "cn-hangzhou" and not any(c[0] == "ListRegions" for c in f.calls)

    f0 = Fake({})
    r0 = find_instance(f0, iid=iid, region="cn-hangzhou")
    assert r0["resolution"] == "not_found" and r0["attempts"] == 1
    assert not any(c[0] == "ListRegions" for c in f0.calls) and f0.region == "cn-hangzhou"

    f2 = Fake({"cn-shanghai": [{"InstanceId": iid, "Status": "Running"}]})
    r2 = find_instance(f2, iid=iid)
    assert r2["instance"] and r2["region"] == "cn-shanghai" and r2["resolution"] == "scan_hit"
    assert any(c[0] == "ListRegions" for c in f2.calls)
    assert f2.region == "cn-shanghai"
    # cached resolution avoids a second scan
    before = len(f2.calls)
    r2b = find_instance(f2, iid=iid)
    assert r2b["region"] == "cn-shanghai" and r2b["resolution"] == "cache"
    assert len(f2.calls) == before + 1

    f3 = Fake({}, regions=("cn-hangzhou", "cn-shanghai"))
    r3 = find_instance(f3, iid="b" * 32)
    assert r3["resolution"] == "not_found" and "未找到" in failure_reason(r3)

    class Deny(Fake):
        def run(self, action, params=None, region=None, **kw):
            if action == "ListInstances":
                return {"_error": "Forbidden.RAM: no permission"}
            return super().run(action, params, region, **kw)
    r4 = find_instance(Deny({}), iid=iid, region="cn-hangzhou")
    assert r4["resolution"] == "api_error" and "只读凭证" in failure_reason(r4)
    print("[selfcheck] _instance_lookup OK")


if __name__ == "__main__":
    selfcheck()
