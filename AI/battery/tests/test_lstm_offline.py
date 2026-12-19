import numpy as np
import pandas as pd

from ev_battery_ml.lstm_data import make_windows, read_raw, trace_history, train_context_rows
from ev_battery_ml.lstm_evaluation import alarm_openings
from ev_battery_ml.lstm_offline import validation_threshold


def test_windows_end_at_the_target_and_keep_their_trace():
    features = np.arange(18, dtype=np.float32).reshape(9, 2)
    timestamps = np.array([0, 0.25, 0.5, 0.75, 0, 0.5, 1, 1.5, 2])
    history = trace_history(timestamps, features, np.repeat([0, 1], [4, 5]), np.arange(1, 10), 1)
    ends = np.flatnonzero(history.lengths >= 3)
    assert ends.tolist() == [2, 3, 6, 7, 8]
    expected = make_windows(features, ends, 3)
    np.testing.assert_array_equal(expected[:, -1], features[ends])
    np.testing.assert_array_equal(expected[2], features[4:7])
    features[7:] = 500
    np.testing.assert_array_equal(make_windows(features, ends[:3], 3), expected[:3])
    assert train_context_rows(ends[:3], 3, len(features)).tolist() == [True] * 7 + [False] * 2


def test_gaps_nulls_and_repeated_times_restart_history():
    timestamps = np.array([0, 0.5, 1, 1.5, 3.5, 4, 4, 4.5, 5])
    features = np.ones((len(timestamps), 2))
    features[2, 0] = np.nan
    rows = np.array([1, 2, 3, 4, 5, 6, 7, 9, 10])
    result = trace_history(timestamps, features, np.zeros(len(rows)), rows, 1)
    assert result.lengths.tolist() == [1, 2, 0, 1, 1, 2, 1, 1, 2]
    assert result.reasons[3] == "after_invalid_measurement"
    assert list(result.reasons[[4, 6, 7]]) == ["time_or_row_gap"] * 3


def test_filtering_parquet_preserves_frozen_source_row_numbers(tmp_path):
    frame = pd.DataFrame({
        "vehicle_id": ["EV-X", "EV-Y", "EV-X", "EV-Y"],
        "drive_scenario": ["city_drive"] * 4, "seed": [42] * 4, "fault_type": ["none"] * 4,
        "time_s": [0, 0, 1, 1], "fault_active": [False] * 4,
        "cell_voltage_v": [3.0, 3.1, 3.2, 3.3], "cell_temperature_c": [25.0] * 4,
    })
    path = tmp_path / "source.parquet"
    frame.to_parquet(path, index=False, row_group_size=2)
    result = read_raw(path, ["EV-Y"])
    assert result["source_row"].tolist() == [2, 4]
    assert result["cell_voltage_v"].tolist() == [3.1, 3.3]


def test_episode_policy_opens_closes_and_resets_at_gaps():
    labels = [1, 1, 1, 0, 1, 0, 0, 1, 1]
    assert alarm_openings(labels, [0] * len(labels), 2, 2).tolist() == [1, 8]
    assert alarm_openings([1, 1, 1], [0, 1, 1], 2, 2).tolist() == [2]


def test_validation_threshold_uses_labeled_scores():
    labels = np.array([0, 0, 1, 1])
    probabilities = np.array([0.1, 0.2, 0.8, 0.9])
    assert validation_threshold(labels, probabilities) == 0.8
