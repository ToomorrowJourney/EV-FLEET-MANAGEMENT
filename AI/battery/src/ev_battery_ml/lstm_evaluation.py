"""Offline scores for identical v1 targets and for complete simulated episodes."""

import numpy as np
import pandas as pd

from .train import score


def cohort_counts(cohort):
    eligible = cohort.loc[cohort["eligible"]]
    return {
        "v1_labeled_targets": len(cohort),
        "eligible": len(eligible),
        "excluded": len(cohort) - len(eligible),
        "eligible_labels": {str(label): int(n) for label, n in eligible["y"].value_counts().items()},
        "excluded_by_reason": {reason: int(n) for reason, n in cohort["excluded_reason"].value_counts().items()},
    }


def point_scores(frame, columns):
    return {name: score(frame["y"].to_numpy(), frame[column].to_numpy()) for name, column in columns.items()}


def alarm_openings(labels, segments, open_after, close_after):
    """Return the sample indices at which a new alert opens in each segment."""
    openings = []
    active = False
    anomaly_streak = normal_streak = 0
    previous_segment = None
    for index, (label, segment) in enumerate(zip(labels, segments, strict=True)):
        if segment != previous_segment:
            active = False
            anomaly_streak = normal_streak = 0
        previous_segment = segment
        if label == 1:
            normal_streak = 0
            if not active:
                anomaly_streak += 1
                if anomaly_streak == open_after:
                    openings.append(index)
                    active = True
                    anomaly_streak = 0
        else:
            anomaly_streak = 0
            if active:
                normal_streak += 1
                if normal_streak == close_after:
                    active = False
                    normal_streak = 0
    return np.asarray(openings, dtype=np.int64)


def episode_scores(test, evaluated, predictions, policy, generator):
    """Use the first fault_active sample as the simulated onset, before v1 edge trim."""
    config = policy["config"]
    open_after = int(config["consecutive_anomalous"])
    close_after = int(config["consecutive_normal_to_resolve"])
    injected = generator["config"]["faults"]
    trace_results = []
    for _, trace in test.rows.groupby("trace_id", sort=False):
        first = trace.iloc[0]
        times = trace["time_s"].to_numpy()
        active = trace["fault_active"].to_numpy(dtype=bool)
        if first.fault_type != "none":
            duration = times[-1] - times[0]
            start = times[0] + injected["start_fraction"] * duration
            end = times[0] + injected["end_fraction"] * duration
            if not np.array_equal(active, (times >= start) & (times <= end)) or not active.any():
                raise ValueError("Original sample flags disagree with the simulated injection interval")
        elif active.any():
            raise ValueError("A normal trace contains an injection interval")

        left, right = np.searchsorted(evaluated, [trace.index[0], trace.index[-1] + 1])
        endpoints = evaluated[left:right]
        observed = test.rows.iloc[endpoints]
        observed_active = observed["fault_active"].to_numpy(dtype=bool)
        observed_time = observed["time_s"].to_numpy()
        segments = test.history.starts[endpoints]
        first_active = float(times[active][0]) if active.any() else None
        active_counts = np.unique(segments[observed_active], return_counts=True)[1]
        observable = bool((active_counts >= open_after).any())
        for name, labels in predictions.items():
            openings = alarm_openings(labels[left:right], segments, open_after, close_after)
            active_openings = openings[observed_active[openings]]
            first_hit = float(observed_time[active_openings[0]]) if active_openings.size else None
            trace_results.append({
                "model": name, "vehicle_id": first.vehicle_id, "drive_scenario": first.drive_scenario,
                "seed": int(first.seed), "trace_family_id": first.trace_family_id, "fault_type": first.fault_type,
                "onset_s": first_active, "has_episode": bool(active.any()), "observable_episode": observable,
                "first_detection_s": first_hit,
                "detection_delay_s": first_hit - first_active if first_hit is not None else None,
                "false_alarm_opens": int((~observed_active[openings]).sum()),
                "alarm_opens": len(openings), "eligible_raw_points": len(endpoints),
            })

    by_trace = pd.DataFrame(trace_results)
    summaries = {}
    for name, rows in by_trace.groupby("model", sort=True):
        fault_intervals = rows.loc[rows["has_episode"]]
        observable = fault_intervals.loc[fault_intervals["observable_episode"]]
        delays = observable["detection_delay_s"].dropna()
        summaries[name] = {
            "normal_traces": len(rows) - len(fault_intervals),
            "simulated_fault_episodes": len(fault_intervals),
            "observable_fault_episodes": len(observable),
            "detected_fault_episodes": len(delays),
            "detection_rate": len(delays) / len(observable) if len(observable) else None,
            "false_alarm_opens": int(rows["false_alarm_opens"].sum()),
            "false_alarm_opens_on_normal_traces": int(rows.loc[~rows["has_episode"], "false_alarm_opens"].sum()),
            "median_delay_s": float(delays.median()) if not delays.empty else None,
            "p90_delay_s": float(delays.quantile(0.9)) if not delays.empty else None,
            "max_delay_s": float(delays.max()) if not delays.empty else None,
        }
    return summaries, by_trace
