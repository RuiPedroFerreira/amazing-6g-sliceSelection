"""Gerador ≠ preditor: nenhum preditor pode chegar ao módulo do estado verdadeiro."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import slicesel

PREDICTORS = ["slicesel.twin.learned", "slicesel.twin.analytic", "slicesel.twin.reservation"]
TRUTH = "slicesel.twin.truth"
SRC = Path(slicesel.__file__).parent


@pytest.mark.parametrize("module", PREDICTORS)
def test_importing_predictor_does_not_load_truth(module):
    code = f"import sys, {module}; print({TRUTH!r} in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_no_module_except_truth_imports_truth_by_name():
    offenders = []
    for path in SRC.rglob("*.py"):
        if path.name == "truth.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
            if any(n == TRUTH or n.startswith(TRUTH + ".") for n in names):
                offenders.append(str(path.relative_to(SRC)))
    assert offenders == []


# o estado verdadeiro só pode usar a física partilhada e a forma dos dados, nunca o preditor
TRUTH_MAY_IMPORT = {
    "slicesel.twin.config",
    "slicesel.twin.config.CellConfig",
    "slicesel.twin.delay",
    "slicesel.twin.inventory",
    "slicesel.twin.transport",
}
PREDICTOR_MODULES = [
    "slicesel.twin.learned",
    "slicesel.twin.analytic",
    "slicesel.twin.reservation",
    "slicesel.twin.admission",
    "slicesel.twin.scenarios",
    "slicesel.matching",
    "slicesel.alternatives",
    "slicesel.constraints",
]


def test_truth_imports_nothing_from_the_predictor():
    tree = ast.parse((SRC / "twin" / "truth.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("slicesel"):
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported |= {a.name for a in node.names if a.name.startswith("slicesel")}
    assert imported <= TRUTH_MAY_IMPORT | {"slicesel.twin"}
    code = f"import sys, {TRUTH}; print([m for m in {PREDICTOR_MODULES!r} if m in sys.modules])"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
