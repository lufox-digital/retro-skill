#!/usr/bin/env -S uv run --script
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Summarize measured task events without importing prompts or arguments."""

import itertools
import math
from collections import Counter


def timing(events):
    stages = Counter()
    seconds = Counter()
    for previous, event in itertools.pairwise(events):
        duration = event["at"] - previous["at"]
        if not math.isfinite(duration) or duration < 0:
            raise ValueError("invalid timestamps")
        mode = "unknown" if event["recovered"] else previous["mode"]
        seconds[mode] += duration
        if mode == "active":
            stages[previous["stage"]] += duration
    return stages, seconds


def repetition(event, signal, key, signals, seen, failures):
    identity = (signal, key, event["head"], event["harness"])
    if event.get("result") == "failed":
        failures[identity] += 1
        if failures[identity] > 1:
            signals["repeated-failure"] += 1
    if signal in (
        "read",
        "query",
        "check",
        "reload",
        "delegate",
        "authorize",
        "discover",
    ):
        if signal == "check" and event.get("result") != "successful":
            return
        seen[identity] += 1
        if seen[identity] > 1:
            signals["repeated-" + signal] += 1


def summarize(record):
    events = record["events"]
    stages, seconds = timing(events)
    seen = Counter()
    signals = Counter()
    counts = Counter()
    failures = Counter()
    outcomes = {}
    for event in events:
        signal = event.get("signal")
        key = event.get("key")
        if (event.get("output_bytes") or 0) > 100000:
            signals["large-output"] += 1
        if signal:
            counts[signal] += 1
            if signal in ("accept", "verify"):
                outcomes[signal] = event.get("result")
        if not key:
            continue
        repetition(event, signal, key, signals, seen, failures)
    return {
        "source": "measured-events",
        "harness": record["snapshot"]["harness"],
        "seconds": dict(seconds),
        "stages": dict(stages),
        "counts": dict(counts),
        "outcomes": outcomes,
        "investigate": dict(signals),
        "open": events[-1]["mode"] != "done",
        "wall": events[-1]["at"] - events[0]["at"],
    }
