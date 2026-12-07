# Stage 6 independent translation evaluation

## For the request author and label reviewer

An operator or domain specialist writes original English requests from their own experience. Include requests for a new service, changes to an existing service and situations where the operator needs clarification. An item can contain several English user turns in chronological order. Choose the mix and record the counts before evaluation. The evaluation clock is 4 December 2013 at 12:00 UTC.

A second person labels the requests directly from the text. The author and reviewer resolve disagreements together and keep the agreed file. Work from the service catalogue and field definitions. Keep development examples, prompts and model outputs out of this process.

Use a UTF-8 JSON object with a `cases` array. Each case has a unique string `id`, a nonempty array of English strings `turns`, and an `expected` object.

| Expected outcome | What to put in `expected` |
|---|---|
| New service | Set `kind` to `new`. In `nest`, give `slice_type` (`eMBB`, `URLLC` or `mMTC`) and the requirements expressed in the request. The optional fields are `dl_throughput_mbps`, `ul_throughput_mbps` (both per device), `latency_ms`, `availability_pct`, `max_devices`, `area` (cell IDs), `time_window` (ISO start and optional end with time zone), `isolation` (`shared`, `logical`, `dedicated`) and `priority` (1–5). For a named area, a catalogue `zone` beside `nest` expands to its cells. |
| Modification | Set `kind` to `modify`. Give the string `target_slice_id`, the `metric`, `change_type` and numeric `value`. Include `target_cell_id` and ISO duration `deadline` when expressed. The metrics are the two throughput fields, latency, availability and device count listed above. The operations are `increase_percent`, `decrease_percent` and `set_absolute`. |
| Clarification | Set `kind` to `clarify` and give a short English `reason` explaining what the operator must establish before acting. |

For either actionable outcome, record expressed decision preferences in an optional `priorities` object. Its keys are `qos_fit`, `resource_cost`, `isolation`, `sla_risk` and `deployment_time`. Its values are `normal`, `high` and `critical`. Include a stated NEST requirement even if its value equals the catalogue default. Omitting a requirement lets the reference completion record the default and its source. Missing modification deadlines stay absent at translation. [Zone catalogue](../../src/slicesel/twin/zones.json) · [NEST references](../../src/slicesel/nest/templates/)

From the project root, run the following command on the agreed file. It validates the labels offline, expands the references and prints the case counts and SHA-256 of the original file.

```sh
uv run python scripts/stage6_freeze.py /path/to/labelled-requests.json
```

The implementation team can correct identifiers and tune prompts on the 71 development requests while the author and reviewer prepare this family independently. The custodian keeps the new texts and labels private until the translator and its settings are fixed. Before scoring, share the fingerprint and counts and use that exact file for every engine.

## Future independent comparison

Stage 7 uses Sonnet under the operational decision in the [stage 6 report](../../reports/etapa-6.md). This protocol can revisit the reference on fresh requests.

Before opening the corpus, record the translator commit, model IDs or digests, inference settings and costing basis for API and local execution. Evaluate rules, standalone Qwen, Sonnet and Opus on the same turns in the same order, with one primary run per engine. Keep automatic fallback runs and repeatability checks as separate observations.

Count one hit per actionable case when the complete returned request matches the reference, including priorities and assumption provenance. For a clarification case, credit an English clarification addressing the labelled ambiguity. Have the label reviewer judge it with engine names hidden. A transport failure, invalid output or generic rejection earns zero. Report counts overall and by outcome. Select on total hits, then lower median seconds per request, then lower comparable cost per request. Report a remaining tie if the costs cannot be compared. Any later changes informed by these results require fresh evidence for an independent accuracy claim.
