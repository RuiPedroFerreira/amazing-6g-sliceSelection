"""Slicing UdG/UPC (Zenodo 10610616, CC BY 4.0): simulações de rede de transporte.

Lê diretamente do zip (cerca de 7 GB se extraído). O ``datanetAPI.py`` que
acompanha o registo não é usado: os ``slices_*.json`` são lidos como JSON puro,
sem jsonpickle, que pode executar código.

O atraso vem em média e percentis até p90: o dataset não tem p95 nem p99.
Um fluxo com perda total (≥ 99,9 %) fica com atraso e jitter a NaN.
Unidades: bit/s, pacotes por unidade de tempo e atraso em segundos.
"""

import json
import math
import tarfile
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

import pandas as pd

from slicesel.datasets import raw_dir
from slicesel.nest.schema import SliceType

# ordem dos campos de cada fluxo em simulationResults.txt
_RESULT_FIELDS = (
    "bandwidth_kbps", "pkts_gen", "pkts_drop", "delay_avg_s", "delay_ln_avg",
    "delay_p10_s", "delay_p20_s", "delay_p50_s", "delay_p80_s", "delay_p90_s", "jitter_s2",
)


@dataclass(frozen=True)
class UdgSample:
    sample_id: str
    n_nodes: int
    flows: pd.DataFrame


def _tar_lines(archive: zipfile.ZipFile, member: str, name: str) -> Iterator[str]:
    """Linhas de um ficheiro dentro de um tar.gz dentro do zip, em fluxo."""
    with archive.open(member) as raw, tarfile.open(fileobj=raw, mode="r|gz") as tar:
        for info in tar:
            if info.name.rsplit("/", 1)[-1] == name:
                for line in tar.extractfile(info):
                    yield line.decode()
                return
    raise ValueError(f"{member}: falta {name}")


def _flows(result_line: str, slices: list[dict], sample_id: str) -> tuple[int, pd.DataFrame]:
    entries = result_line.rstrip("\n").split("|", 1)[1].split(";")
    n = math.isqrt(len(entries))  # matriz n×n por linhas; sobra o ';' final
    rows = []
    for slice_ in slices:
        for flow in slice_["flows"]:
            src, dst = flow["origin_node"], flow["destination"]
            values = entries[src * n + dst].split(",")
            result = dict(zip(_RESULT_FIELDS, map(float, values), strict=True))
            if result["delay_avg_s"] < 0:
                # só se compreende sem atraso se (quase) todos os pacotes se perderam;
                # as taxas são arredondadas, daí não se exigir drop == gen
                if not (result["pkts_gen"] > 0 and result["pkts_drop"] >= 0.999 * result["pkts_gen"]):
                    raise ValueError(f"{sample_id}: fluxo {src}->{dst} sem resultado")
                result.update({k: math.nan for k in _RESULT_FIELDS[3:]})
            del result["bandwidth_kbps"], result["delay_ln_avg"]
            path = tuple(json.loads(flow["path"]))
            rows.append(
                {
                    "slice_id": slice_["number"],
                    "slice_type": SliceType(slice_["type"]),
                    "src": src,
                    "dst": dst,
                    "path": path,
                    "hops": len(path) - 1,
                    "bandwidth_bps": flow["bandwidth"],
                    "delta": slice_["delta"],
                    **result,
                }
            )
    return n, pd.DataFrame(rows)


def _samples(archive: zipfile.ZipFile, member: str) -> Iterator[UdgSample]:
    prefix = member.rsplit("/", 1)[0] + "/" if "/" in member else ""
    name = member.rsplit("/", 1)[-1].removesuffix(".tar.gz")
    # duas passagens: o estado vem no tar depois dos resultados
    stable = [";OK;" in line for line in _tar_lines(archive, member, "stability.txt")]
    inputs = list(_tar_lines(archive, member, "input_files.txt"))
    results = _tar_lines(archive, member, "simulationResults.txt")
    for index, (ok, used, result) in enumerate(zip(stable, inputs, results)):
        if not ok:  # simulação que não estabilizou
            continue
        slices_file = used.split(";")[3]
        slices = json.loads(archive.read(f"{prefix}slices/{slices_file}"))
        sample_id = f"{name}/{index}"
        n_nodes, flows = _flows(result, slices, sample_id)
        yield UdgSample(sample_id, n_nodes, flows)


def iter_udg_samples(path: Path | None = None, limit: int | None = None) -> Iterator[UdgSample]:
    """Amostras estáveis, por ordem dos nomes dos tar.gz."""
    path = path or raw_dir("udg") / "slicing-simulations.zip"

    def generate() -> Iterator[UdgSample]:
        with zipfile.ZipFile(path) as archive:
            for member in sorted(m for m in archive.namelist() if m.endswith(".tar.gz")):
                yield from _samples(archive, member)

    return islice(generate(), limit)
