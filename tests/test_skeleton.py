import importlib
import sys

import pytest


def test_python_version():
    assert sys.version_info[:2] == (3, 11)


@pytest.mark.parametrize(
    "name",
    ["slicesel", "slicesel.intent", "slicesel.nest", "slicesel.twin", "slicesel.mcdm", "slicesel.actuation"],
)
def test_package_importable(name):
    importlib.import_module(name)
