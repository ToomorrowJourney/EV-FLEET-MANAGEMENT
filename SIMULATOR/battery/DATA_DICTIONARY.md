# Data Dictionary

| Column | Meaning |
|---|---|
| `time_s` | Simulation time |
| `vehicle_id` | Virtual vehicle identifier |
| `drive_scenario` | city_drive, rapid_acceleration, regenerative_braking |
| `model_type` | PyBaMM model family |
| `parameter_set` | PyBaMM parameter-set name |
| `seed` | Reproducibility seed |
| `current_command_a` | Requested drive-profile current |
| `current_a` | Simulated or fault-transformed current |
| `cell_voltage_v` | Cell terminal voltage |
| `pack_voltage_v` | Simplified series pack voltage |
| `cell_temperature_c` | Lumped cell temperature |
| `discharge_capacity_ah` | PyBaMM discharge capacity |
| `nominal_capacity_ah` | Parameter-set nominal cell capacity |
| `soc_estimate` | Telemetry-oriented approximate SOC |
| `soh_target` | Declared aging scenario |
| `dataset_class` | normal, aging, or fault |
| `condition_type` | healthy, naturally_aged_proxy, or hardware_or_sensor_fault_proxy |
| `fault_type` | Exact injected fault name |
| `fault_active` | Whether the injected fault is active at that timestamp |
| `ground_truth_basis` | Why the row has its label |
