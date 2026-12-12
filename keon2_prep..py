import json
import math
import statistics
import sys
from pathlib import Path


def _is_extremum(actions: list[dict], i: int) -> bool:
    if i == 0 or i == len(actions) - 1:
        return True
    d1 = actions[i]["pos"] - actions[i - 1]["pos"]
    d2 = actions[i + 1]["pos"] - actions[i]["pos"]
    return (d1 > 0 and d2 <= 0) or (d1 < 0 and d2 >= 0) or (d1 == 0 and d2 != 0)


def simplify_non_reversals(actions: list[dict], min_dt_ms: int = 175) -> list[dict]:
    """Keep all turnaround extrema; thin dense intermediate ramp points below min_dt_ms."""
    if len(actions) <= 2:
        return actions

    kept = [actions[0]]
    for i in range(1, len(actions) - 1):
        if _is_extremum(actions, i):
            kept.append(actions[i])
        elif (actions[i]["at"] - kept[-1]["at"]) >= min_dt_ms:
            kept.append(actions[i])
    kept.append(actions[-1])
    return kept


def resample_fast_bursts(actions: list[dict], min_dt_ms: int = 175) -> list[dict]:
    """
    Converts bursts with dt < min_dt_ms into smooth beat-locked oscillations
    with every transition >= min_dt_ms, while leaving slower sections untouched.
    """
    if len(actions) <= 2:
        return actions

    n = len(actions)
    fast_seg = [(actions[i + 1]["at"] - actions[i]["at"]) < min_dt_ms for i in range(n - 1)]

    out = []
    i = 0
    while i < n - 1:
        if not fast_seg[i]:
            out.append(dict(actions[i]))
            i += 1
            continue

        # Found start of a fast segment run [start .. end]
        start = i
        while i < n - 1 and fast_seg[i]:
            i += 1
        end = i  # inclusive point index

        burst = actions[start : end + 1]
        total_dur = burst[-1]["at"] - burst[0]["at"]

        # Case 1: Short isolated fast twitch (not a multi-stroke burst)
        if total_dur < min_dt_ms or len(burst) <= 2:
            # Skip interior twitch points if total gap is too short; keep start
            if not out or (burst[0]["at"] - out[-1]["at"]) >= min_dt_ms:
                out.append(dict(burst[0]))
            continue

        # Case 2: Multi-stroke fast oscillation burst -> resample to >= min_dt_ms alternating strokes
        dts = [burst[k + 1]["at"] - burst[k]["at"] for k in range(len(burst) - 1)]
        med_dt = max(1.0, statistics.median(dts))
        mult = max(2, math.ceil(min_dt_ms / med_dt))
        target_step = max(float(min_dt_ms), mult * med_dt)

        num_steps = max(1, round(total_dur / target_step))
        while num_steps > 1 and (total_dur / num_steps) < min_dt_ms:
            num_steps -= 1
        actual_step = total_dur / num_steps

        out.append(dict(burst[0]))

        # Initial direction from start of burst
        going_up = burst[1]["pos"] >= burst[0]["pos"]

        for s in range(1, num_steps):
            t_s = round(burst[0]["at"] + s * actual_step)
            # Sample local envelope around t_s to preserve stroke depth & drift
            win = [p["pos"] for p in burst if abs(p["at"] - t_s) <= actual_step * 0.85]
            if not win:
                win = [p["pos"] for p in burst]

            pos_s = max(win) if going_up else min(win)
            out.append({"at": int(t_s), "pos": float(pos_s)})
            going_up = not going_up

        # End point of burst is handled as start of next segment (or appended at end)
        i = end

    # Append final point safely >= min_dt_ms after previous
    last = dict(actions[-1])
    if not out:
        out.append(last)
    elif (last["at"] - out[-1]["at"]) >= min_dt_ms:
        out.append(last)
    else:
        # Replace final point if too close so final destination is preserved
        if len(out) >= 2 and (last["at"] - out[-2]["at"]) >= min_dt_ms:
            out[-1] = last

    return out

def enforce_min_dt(actions: list[dict], min_dt_ms: int) -> list[dict]:
    """Guarantees every consecutive action gap is >= min_dt_ms."""
    if len(actions) <= 2:
        return actions
    kept = [actions[0]]
    for p in actions[1:-1]:
        if (p["at"] - kept[-1]["at"]) >= min_dt_ms:
            kept.append(p)
    last = actions[-1]
    if (last["at"] - kept[-1]["at"]) >= min_dt_ms:
        kept.append(last)
    elif len(kept) >= 2 and (last["at"] - kept[-2]["at"]) >= min_dt_ms:
        kept[-1] = last
    return kept

def limit_speed_keon2(actions: list[dict], max_speed_us: float = 360.0) -> tuple[list[dict], dict]:
    """
    Center-scales fast bursts and guarantees zero segments exceed max_speed_us.
    """
    if len(actions) <= 1:
        return actions, {"peak_orig_speed": 0.0, "modified_points": 0}

    pts = [{"at": int(a["at"]), "pos": float(max(0, min(100, a["pos"])))} for a in actions]
    n = len(pts)

    peak_orig_speed = 0.0
    is_fast_seg = [False] * (n - 1)
    for i in range(n - 1):
        dt_s = max(0.001, (pts[i + 1]["at"] - pts[i]["at"]) / 1000.0)
        spd = abs(pts[i + 1]["pos"] - pts[i]["pos"]) / dt_s
        peak_orig_speed = max(peak_orig_speed, spd)
        if spd > max_speed_us:
            is_fast_seg[i] = True

    # Pass 1: Center-preserving scaling on consecutive fast segments
    i = 0
    while i < len(is_fast_seg):
        if not is_fast_seg[i]:
            i += 1
            continue
        start = i
        while i < len(is_fast_seg) and is_fast_seg[i]:
            i += 1
        end = i
        if end - start >= 2:
            vals = [pts[k]["pos"] for k in range(start, end + 1)]
            mid = (min(vals) + max(vals)) / 2.0
            worst_ratio = 1.0
            for k in range(start, end):
                dt_s = max(0.001, (pts[k + 1]["at"] - pts[k]["at"]) / 1000.0)
                spd = abs(pts[k + 1]["pos"] - pts[k]["pos"]) / dt_s
                if spd > max_speed_us:
                    worst_ratio = min(worst_ratio, max_speed_us / spd)
            for k in range(start + 1, end):
                pts[k]["pos"] = mid + (pts[k]["pos"] - mid) * worst_ratio

    # Pass 2: Strict forward clamp (use floor/int towards target so rounding never nudges over max_speed)
    out = [{"at": pts[0]["at"], "pos": round(pts[0]["pos"])}]
    for k in range(1, n):
        dt_s = max(0.001, (pts[k]["at"] - out[-1]["at"]) / 1000.0)
        max_dp = max_speed_us * dt_s
        prev = out[-1]["pos"]
        target = pts[k]["pos"]
        diff = target - prev

        if abs(diff) > max_dp:
            # Truncate step toward target so integer rounding stays <= max_speed_us
            step = math.floor(max_dp) if diff > 0 else -math.floor(max_dp)
            clamped = prev + step
        else:
            clamped = round(target)

        out.append({"at": pts[k]["at"], "pos": int(max(0, min(100, clamped)))})

    modified = sum(1 for a, b in zip(pts, out) if round(a["pos"]) != b["pos"])
    return out, {"peak_orig_speed": peak_orig_speed, "modified_points": modified}


def process_funscript(
    input_path: Path,
    output_path: Path | None = None,
    max_speed_us: float = 360.0,
    min_dt_ms: int = 175,
) -> Path:
    with input_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    raw = sorted(data.get("actions", []), key=lambda a: a["at"])
    deduped = []
    for a in raw:
        pos = float(max(0, min(100, a["pos"])))
        at = int(a["at"])
        if deduped and at == deduped[-1]["at"]:
            deduped[-1] = {"at": at, "pos": pos}
        else:
            deduped.append({"at": at, "pos": pos})

    orig_peak = max(
        (
            abs(deduped[i + 1]["pos"] - deduped[i]["pos"])
            / max(0.001, (deduped[i + 1]["at"] - deduped[i]["at"]) / 1000.0)
            for i in range(len(deduped) - 1)
        ),
        default=0.0,
    )

    stage1 = simplify_non_reversals(deduped, min_dt_ms=min_dt_ms)
    stage2 = enforce_min_dt(resample_fast_bursts(stage1, min_dt_ms=min_dt_ms), min_dt_ms=min_dt_ms)
    final_actions, _ = limit_speed_keon2(stage2, max_speed_us=max_speed_us)

    # Compute final verified bounds
    if len(final_actions) >= 2:
        final_dts = [final_actions[i + 1]["at"] - final_actions[i]["at"] for i in range(len(final_actions) - 1)]
        final_spds = [
            abs(final_actions[i + 1]["pos"] - final_actions[i]["pos"])
            / max(0.001, (final_actions[i + 1]["at"] - final_actions[i]["at"]) / 1000.0)
            for i in range(len(final_actions) - 1)
        ]
        min_out_dt = min(final_dts)
        max_out_spd = max(final_spds)
    else:
        min_out_dt = 0
        max_out_spd = 0.0

    data["actions"] = final_actions
    if output_path is None:
        output_path = input_path.with_name(f"{input_path.stem}_keon2.funscript")

    with output_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))

    print(
        f"Saved: {output_path.name}\n"
        f"  Points: {len(deduped)} -> {len(final_actions)}\n"
        f"  Original peak speed: {orig_peak:.1f} u/s\n"
        f"  Verified output bounds: min_dt = {min_out_dt} ms | max_speed = {max_out_spd:.1f} u/s"
    )
    return output_path


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python keon2_prep.py <file_or_folder.funscript> [max_speed_us=360] [min_dt_ms=175]")
        sys.exit(1)

    target = Path(sys.argv[1])
    max_spd = float(sys.argv[2]) if len(sys.argv) >= 3 else 360.0
    min_dt = int(sys.argv[3]) if len(sys.argv) >= 4 else 175

    if target.is_dir():
        for fp in target.glob("*.funscript"):
            if not fp.stem.endswith("_keon2"):
                process_funscript(fp, max_speed_us=max_spd, min_dt_ms=min_dt)
    else:
        process_funscript(target, max_speed_us=max_spd, min_dt_ms=min_dt)
