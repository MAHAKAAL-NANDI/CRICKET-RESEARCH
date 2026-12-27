#!/usr/bin/env python3
"""Run active cricket data providers from the single shared source registry.

Provider adapters are deliberately isolated: one unavailable source must not stop
other providers from contributing. Final section validators decide sufficiency.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

from source_hub import SOURCE_ADAPTERS

ROOT = Path(__file__).resolve().parents[1]


# Bound the total collection window so slow public endpoints cannot hold the
# report pipeline for the sum of every provider's maximum timeout.
TOTAL_BUDGET_SECONDS = 45 * 60
PROVIDER_TIMEOUT_CAPS = {
    "cricsheet": 180, "cricbuzz": 120, "opencricket": 240,
    "cricket_australia": 120, "bigballsdata": 180, "fenstats": 120,
    "google_discovered": 180, "official_league_sources": 120,
    "pcb": 120, "pavilion_t20_max": 120, "espncricinfo": 480,
}
PROVIDER_PRIORITY = {
    "cricsheet": 0, "cricbuzz": 1, "opencricket": 2,
    "cricket_australia": 3, "bigballsdata": 4, "fenstats": 5,
    "google_discovered": 99, "official_league_sources": 7,
    "pcb": 8, "pavilion_t20_max": 9, "espncricinfo": 10,
}

# Reserve the final Google gap-fill window so a slow primary source cannot
# consume the entire collection budget before discovery gets its turn.
GOOGLE_GAP_FILL_RESERVE_SECONDS = PROVIDER_TIMEOUT_CAPS["google_discovered"]


def run_adapters():
    failures = []
    deadline = time.monotonic() + TOTAL_BUDGET_SECONDS
    adapters = sorted(
        enumerate(SOURCE_ADAPTERS),
        key=lambda item: (PROVIDER_PRIORITY.get(item[1]["provider"], 99), item[0]),
    )
    for _, adapter in adapters:
        remaining = deadline - time.monotonic()
        provider = adapter["provider"]
        command = adapter["command"]
        if provider != "google_discovered" and remaining <= GOOGLE_GAP_FILL_RESERVE_SECONDS:
            failures.append((provider, command, "reserved final collection window for Google gap-fill"))
            print("Reserving the final collection window for Google gap-fill; skipping remaining primary adapters.", flush=True)
            continue
        if remaining <= 0:
            failures.append((provider, command, "collection budget exhausted; skipped"))
            print("Collection time budget exhausted; skipping remaining providers.", flush=True)
            continue
        env = os.environ.copy()
        env.update(adapter.get("env") or {})
        # Preserve the workflow's force-refresh switch while translating each
        # collector's historical truthy convention in one place.
        if os.environ.get("FORCE_REFRESH", "").casefold() == "true":
            if provider == "cricsheet":
                env["FORCE_HISTORY_REFRESH"] = "1"
            if provider == "bigballsdata":
                env["FORCE_HISTORY_REFRESH"] = "true"
        if provider == "opencricket" and os.environ.get("OPENCRICKET_API_KEY"):
            env["OPENCRICKET_API_KEY"] = os.environ["OPENCRICKET_API_KEY"]
        if provider == "bigballsdata" and os.environ.get("BIGBALLSDATA_API_KEY"):
            env["BIGBALLSDATA_API_KEY"] = os.environ["BIGBALLSDATA_API_KEY"]
        print(f"\n=== SOURCE ADAPTER: {provider} :: {command} ===", flush=True)
        try:
            timeout = min(
                int(adapter.get("timeout", 90)),
                PROVIDER_TIMEOUT_CAPS.get(provider, 60),
                max(1, int(remaining if provider == "google_discovered"
                              else remaining - GOOGLE_GAP_FILL_RESERVE_SECONDS)),
            )
            print(f"Provider time limit: {timeout}s; collection budget remaining: {int(remaining)}s.", flush=True)
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / command)],
                cwd=ROOT, env=env, timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            failures.append((provider, command, "timeout"))
            print(f"WARNING: {provider} adapter timed out; continuing to independent providers.", flush=True)
            continue
        if result.returncode:
            failures.append((provider, command, f"exit {result.returncode}"))
            print(f"WARNING: {provider} adapter failed ({result.returncode}); continuing.", flush=True)
        else:
            print(f"OK: {provider} adapter completed.", flush=True)
    print("\n=== CENTRAL SOURCE COLLECTION SUMMARY ===")
    print(f"Adapters: {len(SOURCE_ADAPTERS)}; failed/unavailable: {len(failures)}")
    for provider, command, reason in failures:
        print(f"- {provider} / {command}: {reason}")
    # Collection failures are not readiness success or failure. Strict downstream
    # validators consume the merged hub and block any incomplete report.
    return 0


if __name__ == "__main__":
    raise SystemExit(run_adapters())
