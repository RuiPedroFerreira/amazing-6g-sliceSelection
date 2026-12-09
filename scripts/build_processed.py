"""Gera data/processed/ a partir de data/raw/ (uso: uv run python scripts/build_processed.py).

- milan_area.csv.gz: internet, chamadas e SMS por célula e instante, só nas
  células da área do cenário (derivado do Milan: ODbL, não se publica);
- city_internet.csv: internet total da cidade por instante (níveis de carga);
- udg_transport.csv.gz: forma normalizada do atraso de transporte (UdG/UPC), com
  a tabela de mistura do preditor (Monte Carlo, seed fixa) no .json ao lado;
  ``mixture`` só recalcula essa tabela a partir da forma já gravada.
"""

import sys
import time

import pandas as pd

from slicesel.datasets import data_dir, milan, udg
from slicesel.twin import scenarios, zones
from slicesel.twin.transport import TransportShape


def main() -> None:
    out = data_dir() / "processed"
    out.mkdir(parents=True, exist_ok=True)
    wanted = set(sys.argv[1:]) or {"milan", "udg"}
    shape_path = out / "udg_transport.csv.gz"

    if "milan" in wanted:
        t = time.time()
        raw = milan.load_milan(workers=16)
        city = raw.groupby("time").internet.sum().rename("internet")
        city.to_csv(out / "city_internet.csv")
        area = scenarios.prepare_milan(raw[raw.cell_id.isin(set(zones.scenario_area()))])
        area = scenarios.complete_grid(area, city.index)
        area.to_csv(out / "milan_area.csv.gz", index=False)
        print(f"milan: {len(area)} linhas, {area.cell_id.nunique()} células, {time.time() - t:.0f}s")

    if "udg" in wanted:
        t = time.time()
        cols = ["slice_type", "delay_p50_s", "delay_p90_s", "pkts_gen", "pkts_drop"]
        flows = pd.concat(s.flows[cols] for s in udg.iter_udg_samples())
        shape = TransportShape.from_flows(flows)
        shape.save(shape_path)
        print(f"udg: {len(flows)} fluxos, saudáveis {shape.healthy_fraction}, p_lost {shape.p_lost}, "
              f"razões {shape.ratios}, {time.time() - t:.0f}s")

    if "mixture" in wanted:
        t = time.time()
        shape = TransportShape.load(shape_path).with_mixture()
        shape.save(shape_path)
        print(f"mistura: {shape.mixture}, {time.time() - t:.0f}s")


if __name__ == "__main__":
    main()
