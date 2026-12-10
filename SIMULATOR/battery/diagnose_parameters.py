from __future__ import annotations

import pybamm

primary_name = "Prada2013"
fallback_name = "Chen2020"

primary = pybamm.ParameterValues(primary_name)
fallback = pybamm.ParameterValues(fallback_name)

missing = []
for key, value in fallback.items():
    try:
        primary[key]
    except KeyError:
        missing.append(key)

print("PyBaMM version:", pybamm.__version__)
print("Primary set:", primary_name)
print("Fallback set:", fallback_name)
print("Number of missing keys filled:", len(missing))
print("\nFirst missing keys:")
for key in missing[:40]:
    print(" -", key)
