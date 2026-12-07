# Stage 6 · English intent translation

The translator reads an English request or an ordered sequence of English user turns and returns the existing `IntentRequest`. A new service may ask to reuse coverage. It still enters matching as a new service. An existing-service change carries the target, optional cell, metric, operation, value and optional deadline. Both paths use English field names, enum values, validation messages and default-value provenance.

## Running the translators

```sh
echo 'Raise the downlink throughput by 5% on slice 1 in cell 1 within 10 minutes.' |
  uv run python -m slicesel.intent --engine rules --at 2030-01-02T10:00:00Z
```

This produces `kind=modify`, `target_slice_id="1"`, `target_cell_id=1`, `metric=dl_throughput_mbps`, `change_type=increase_percent`, `value=5` and `deadline=PT10M`. A missing deadline stays absent for the operator default at admission. For new services, the reference NEST completes missing requirements and records their sources. A named zone resolves against the Milan catalogue. The default window starts at the supplied request time. The CLI uses the current UTC time when `--at` is omitted.

`--engine ollama` calls the local `qwen2.5:14b` through the Ollama chat API with temperature 0, seed 606 and a JSON schema. The prompt retrieves matching zone, service-class and attribute definitions from the local catalogue. The model first classifies the requested outcome from all turns as `new`, `modify` or `clarify`. It then extracts the fields. On a disagreement, a named modification can be confirmed when the rules independently recover the same target, cell, metric, operation and value. Conflicting change details require clarification. For other disagreements the standalone model rereads the original turns once with a schema restricted to the classified type. Routine translation takes two model calls. A scoped reread takes a third. An unresolved intent at classification returns an English clarification after one call.

A new tenant can ask to use a named host. An instruction to change that host's throughput, latency or device count is a modification. Both translators ground literal scope identifiers in the user turns before validation. On a type disagreement, automatic mode can use a rules translation that matches the classification and labels the result `engine=rules`. On extraction failure, the rules fallback must also respect the established type. If the model is unavailable before classification, automatic mode can use rules alone.

## Evaluation design

- The paired evaluation has 15 ORION intents (five per labelled type), 20 CAIF conversations (four at each length from one to five turns), nine generated new-service requests and 15 generated modifications. Both engines saw the same 59 inputs with a fixed request clock. The standalone Ollama column includes field extraction by the model. The auto column counts results from the engine actually selected. The rule parser also ran on all 100 ORION and all 500 CAIF records.
- The paired public sample uses seed 607 after excluding the seed-606 pilot texts within each stratum and collapsing identical inputs within the stratum. The pilot informed the use of schema-constrained generation. The literal-scope handling was refined during integration. These figures describe a development-stage comparison. The small public sample limits precision.
- Generated requests come from separately worded development and test families. The 24 test cases cover all three service classes, existing coverage, all five modification metrics, percentage increases and decreases, absolute targets and missing or explicit deadlines. The new-service examples include both explicit requirements and operator defaults. The small number of phrasing families limits what the generated results establish about unrestricted English.
- ORION labels service class only, so a correct result means that the translator returned a new service of that class. CAIF compares all seven annotated fields, including the deadline and both target IDs. It exercises paraphrases and multi-turn assembly of two distinct expected modifications. Generated cases compare the complete structured request, including priorities, missing fields and provenance. Rejections count as incorrect in every labelled field. The evaluation ends at translation.

## Results

The baseline in commit `0c42c2d` routed all nine generated placement requests to modification. The same 59 inputs were rerun after the routing change, with the original sampling seed, labels and fixed request time. The nine placement cases comprise one family that informed the repair. The separate live contrast checks exercise three additional placement requests, three changes to named services and two incomplete changes.

| Labelled outcome | Requests | Rules exact | Previous Ollama exact | Current Ollama exact | Auto exact |
|---|---:|---:|---:|---:|---:|
| ORION new service and class | 15 | 6 | 14 | 14 | 14 |
| CAIF annotated change | 20 | 14 | 18 | 19 | 19 |
| Generated new service, complete request | 9 | 9 | 0 | 1 | 9 |
| Generated modification, complete request | 15 | 15 | 15 | 15 | 15 |

Both the standalone model and automatic mode routed all 59 requests to the labelled kind, including all 35 modifications. On the nine placement requests, automatic mode used the rules parser nine times and matched the full reference requests, including defaults and their provenance. The standalone model matched the entire NEST once. It missed the downlink rate in six cases and recorded incorrect assumption metadata in seven. These counts overlap.

Automatic mode matched every labelled field on 57/59 requests. The two remaining errors were a service class in ORION and the service and cell identifiers in a CAIF conversation. Both used Ollama. For comparability, automatic mode and final field validation were evaluated by replaying the same local model responses for identical turns, prompts and schemas. The rule parser ran normally during replay. The per-request auto output records which engine supplied the accepted translation.

Across the full public collections, rules returned the labelled kind and class in 48/100 ORION cases (50 rejections) and all annotated fields in 296/500 CAIF cases (142 rejections). On the paired CAIF sample, rules recovered the deadline in 15/20 cases. In `2shot/sla_slice_94`, for example, the rule parser left the deadline absent when the user expressed it as half an hour. Admission would fill the same 30 minutes from the operator default, giving the deadline incorrect provenance. The rules now recognize change expressions such as “uplift” and explicit identifier phrases such as “slice is ID 1” across turns. See [field counts](etapa6-fields.csv) for every scored field.

All 386 tests passed with local Ollama inference enabled, including the eight English contrast checks. In the three modification checks the assertions cover the target, metric, operation and value as well as the request kind.

## Reproduction

```sh
SLICESEL_TEST_OLLAMA=1 uv run pytest -q tests/test_ollama_routing.py
uv run python scripts/stage6_report.py rules > /tmp/stage6-rules.jsonl
uv run python scripts/stage6_report.py ollama > /tmp/stage6-ollama.jsonl
uv run python scripts/stage6_report.py auto > /tmp/stage6-auto.jsonl
uv run python scripts/stage6_report.py rules --full > /tmp/stage6-census.jsonl
uv run python scripts/stage6_report.py table /tmp/stage6-rules.jsonl /tmp/stage6-ollama.jsonl /tmp/stage6-census.jsonl /tmp/stage6-auto.jsonl
```

The public corpora are read from local data. Each JSONL row contains the source ID, stratum or family, field-level correctness, rejection status and exact match. Public request text stays in the source files. The Ollama model used for the run has digest prefix `7cdf5a0187d5` (Q4_K_M).

## Operator questions for the subsequent validation

1. For a service with shared isolation, how much longer would you wait to give a tenant its own slice, compared with using an existing slice?
2. For a service with logical isolation, how many additional deployment minutes would justify the same change?

In both questions, hold QoS, resource use and third-party risk fixed. With equal criterion weights and the 90-minute time scale, 9 minutes corresponds to an isolation-value increment of 0.10. Ask for the operator's trade-off before showing that PoC value. Operator responses and expert labels belong to the subsequent validation.
