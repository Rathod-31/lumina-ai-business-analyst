"""Bounded loopback HTTP check for a dedicated test instance, no model calls."""
import argparse
import json
import math
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def benchmark(port, path, workers, count):
    def request(_):
        client = build_opener(ProxyHandler({}), NoRedirect())
        start = perf_counter()
        with client.open(f"http://127.0.0.1:{port}/{path}", timeout=5) as response:
            state = json.load(response)["status"]
            if state not in (("alive",) if path == "live" else ("ok", "degraded")):
                raise RuntimeError(state)
        return (perf_counter() - start) * 1000, state

    request(None)
    start = perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(request, range(count)))
    duration = perf_counter() - start
    times = sorted(t for t, _ in results)
    return dict(path=path, workers=workers, requests=count,
                states=sorted({s for _, s in results}), rps=round(count / duration, 1),
                p50_ms=round(times[math.ceil(count * .5) - 1], 2),
                p95_ms=round(times[math.ceil(count * .95) - 1], 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    for path in ("live", "ready"):
        for concurrency in (1, 8):
            print(json.dumps(benchmark(args.port, path, concurrency, 100)))
