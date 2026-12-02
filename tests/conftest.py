import pytest


@pytest.fixture
def nest_fields():
    """Todos os campos obrigatórios de um NEST completo."""
    return {
        "slice_type": "URLLC",
        "dl_throughput_mbps": 2.0,
        "ul_throughput_mbps": 2.0,
        "latency_ms": 10.0,
        "availability_pct": 99.999,
        "max_devices": 100,
        "area": [4259, 4260],
        "time_window": {"start": "2026-12-01T08:00:00+00:00"},
        "isolation": "logical",
        "priority": 3,
    }
