#!/usr/bin/env python3
"""Run active cricket data providers from the single shared source registry.

Provider adapters are deliberately isolated: one unavailable source must not stop
other providers from contributing. Final section validators decide sufficiency.
"""
import os
import subprocess
import sys
from pathlib import Path

from source_hub import SOURCE_ADAPTERS

ROOT = Path(__file__).resolve().parents[1]


def run_adapters():
    failures = []
    for adapter in SOURCE_ADAPTERS:
        provider = adapter["provider"]
        command = adapter["command"]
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
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / command)],
                cwd=ROOT, env=env, timeout=int(adapter.get("timeout", 180)),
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
