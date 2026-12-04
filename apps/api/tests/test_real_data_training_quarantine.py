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
    # Require an unconditional denial as the first executable statement.
    statement = entry.body[0]
    assert isinstance(statement, ast.Raise)
    assert isinstance(statement.exc, ast.Call)
    assert isinstance(statement.exc.func, ast.Name)
    assert statement.exc.func.id == 'PermissionError'
    assert 'quarantined' in statement.exc.args[0].value
    assert len(entry.args.args) == len(args)
