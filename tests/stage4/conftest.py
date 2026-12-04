import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "twin"))  # factories

from slicesel.twin.analytic import AnalyticTwin  # noqa: E402
from slicesel.twin.transport import TransportShape  # noqa: E402

SHAPE = TransportShape.from_flows(pd.DataFrame(
    [{"slice_type": t, "delay_p50_s": 1.0, "delay_p90_s": 1.5, "pkts_gen": 1, "pkts_drop": 0}
     for t in ("eMBB", "URLLC", "mMTC")]
))


@pytest.fixture
def twin():
    return AnalyticTwin(transport=SHAPE)
