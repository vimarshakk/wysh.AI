"""Regression checks for quarantined historical training entry points."""
import ast
from pathlib import Path

import pytest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.mark.parametrize("name,args", [
    ("train_uci_readmission.py", (None, None)),
    ("train_uci_clinical_baselines.py", ("renal", None, None)),
    ("train_nhanes_screening.py", (None, None, {})),
    ("train_ptbxl_cpu.py", (None, None)),
])
def test_training_entry_point_denies_before_data_access(name, args):
    tree = ast.parse((SCRIPTS / name).read_text())
    entry = next(node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name == "train")
    # Execute only the public entry point, without importing optional ML
    # dependencies or executing the historical benchmark implementation.
    namespace = {}
    exec(compile(ast.Module(body=[entry], type_ignores=[]), name, "exec"), namespace)
    with pytest.raises(PermissionError, match="quarantined"):
        namespace["train"](*args)
