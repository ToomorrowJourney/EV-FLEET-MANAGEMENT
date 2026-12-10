import os
from pathlib import Path
import subprocess
import sys

import yaml

from .config import ROOT, SIMULATOR, write_json


def generate(config: Path, *, vehicles=None, seed=None, output=None, python=None):
    options = yaml.safe_load(config.read_text(encoding="utf-8"))
    gen = SIMULATOR
    executable = gen / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    executable = str(python or (executable if executable.is_file() else sys.executable))
    target = Path(output) if output else ROOT / options["output"]
    target = target.resolve()
    if (target/"dataset_manifest.json").exists():
        raise ValueError("Generation output already has a published manifest; choose a separate run directory")
    target.mkdir(parents=True, exist_ok=True)
    env = {**os.environ,"PYBAMM_DISABLE_TELEMETRY":"true","PYTHONUTF8":"1"}
    calls = [[executable,str(gen/"diagnose_parameters.py")],
             [executable,str(gen/"generate_all.py"),"--config",str((ROOT/options["generator_config"]).resolve()),
              "--vehicles",str(vehicles if vehicles is not None else options["vehicles"]),
              "--seed",str(seed if seed is not None else options["seed"]),"--output-dir",str(target)]]
    for command, filename in zip(calls,("diagnose.log","generate.log")):
        with (target/filename).open("w",encoding="utf8") as log:
            result = subprocess.run(command,env=env,stdout=log,stderr=subprocess.STDOUT,check=False)
        if result.returncode:
            failure={"status":"BLOCKED","code":"GENERATOR_FAILED","exit":result.returncode,"log":filename}
            write_json(target/"generation_failure.json",failure)
            raise RuntimeError(f"PyBaMM exited with {result.returncode}; see {target/filename}")
    return target

