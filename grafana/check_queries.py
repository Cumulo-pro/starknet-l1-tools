"""Runs every query of the dashboard against a Prometheus and reports which return nothing.

    python3 grafana/check_queries.py <dashboard.json> <prometheus url> <range> <out.json>

The dashboard variables are replaced by "match everything" and $__range by <range> (e.g. 15m).
Exits 1 if a panel query returns no series, so a renamed upstream metric breaks the check
instead of leaving an empty panel. Annotations are not checked: their queries are empty
whenever nothing happened.
"""

import json
import sys
import urllib.parse
import urllib.request


def query(base: str, expr: str):
    url = f"{base}/api/v1/query?" + urllib.parse.urlencode({"query": expr})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=30) as response:
        answer = json.loads(response.read())
    if answer.get("status") != "success":
        raise RuntimeError(answer)
    return answer["data"]["result"]


def main() -> None:
    dashboard_path, base, rng, out_path = sys.argv[1:5]
    with open(dashboard_path) as f:
        dashboard = json.load(f)
    results, empty = [], 0
    for panel in dashboard["panels"]:
        for t in panel.get("targets", []):
            expr = (
                t["expr"]
                .replace('job=~"$job"', 'job=~".*"')
                .replace('instance=~"$instance"', 'instance=~".*"')
                .replace("$__range", rng)
            )
            try:
                series = query(base, expr)
                error = None
            except Exception as exc:  # a query Prometheus refuses
                series, error = [], str(exc)
            ok = bool(series) and error is None
            empty += not ok
            results.append({"panel": panel["title"], "ref": t["refId"], "series": len(series),
                            "ok": ok, "error": error})
            print(f"{'ok  ' if ok else 'EMPTY'} {panel['title']} [{t['refId']}] series={len(series)}"
                  + (f" error={error}" if error else ""))
    with open(out_path, "w") as f:
        json.dump({"queries": len(results), "empty": empty, "results": results}, f, indent=1)
    print(f"{len(results) - empty} of {len(results)} queries returned data")
    sys.exit(1 if empty else 0)


if __name__ == "__main__":
    main()
