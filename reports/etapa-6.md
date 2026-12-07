# Stage 6 · English intent translation

The translator reads an English request or an ordered sequence of English user turns and returns the existing `IntentRequest`. A new service may ask to reuse coverage. It still enters matching as a new service. An existing-service change carries the target, optional cell, metric, operation, value and optional deadline. Both paths use English field names, enum values, validation messages and default-value provenance.

## Running the translators

```sh
echo 'Raise the downlink throughput by 5% on slice 1 in cell 1 within 10 minutes.' |
  uv run python -m slicesel.intent --engine rules --at 2030-01-02T10:00:00Z
```

This produces `kind=modify`, `target_slice_id="1"`, `target_cell_id=1`, `metric=dl_throughput_mbps`, `change_type=increase_percent`, `value=5` and `deadline=PT10M`. A missing deadline stays absent for the operator default at admission. For new services, the reference NEST completes missing requirements and records their sources. A named zone resolves against the Milan catalogue. The default window starts at the supplied request time. The CLI uses the current UTC time when `--at` is omitted.

`--engine ollama` calls the local `qwen2.5:14b` through the Ollama chat API with temperature 0, seed 606 and a JSON schema. The prompt retrieves matching zone, service-class and attribute definitions from the local catalogue. The model extracts a partial request. Both paths ground literal scope identifiers in the user turns, resolve location and validate the final request. In a smoke test the model described a literal ID as “slice 1” and omitted an explicitly named cell. Resolving those two fields against the input preserves the service key used by the twin. `--engine auto` uses the rules fallback on a model transport or validation failure and records the engine that supplied the result. A semantically incorrect but valid model answer can still pass validation.

## Evaluation design

- The paired evaluation has 15 ORION intents (five per labelled type), 20 CAIF conversations (four at each length from one to five turns), nine generated new-service requests and 15 generated modifications. Both engines saw the same 59 inputs with a fixed request clock. Neither used the fallback in the comparison. The rule parser also ran on all 100 ORION and all 500 CAIF records.
- The paired public sample uses seed 607 after excluding the seed-606 pilot texts within each stratum and collapsing identical inputs within the stratum. The pilot informed the use of schema-constrained generation. The literal-scope handling was refined during integration. These figures describe a development-stage comparison. The small public sample limits precision.
- Generated requests come from separately worded development and test families. The 24 test cases cover all three service classes, existing coverage, all five modification metrics, percentage increases and decreases, absolute targets and missing or explicit deadlines. The new-service examples include both explicit requirements and operator defaults. The small number of phrasing families limits what the generated results establish about unrestricted English.
- ORION labels service class only, so a correct result means that the translator returned a new service of that class. CAIF compares all seven annotated fields, including the deadline and both target IDs. It exercises paraphrases and multi-turn assembly of two distinct expected modifications. Generated cases compare the complete structured request, including priorities, missing fields and provenance. Rejections count as incorrect in every labelled field. The evaluation ends at translation.

## Results

| Source and scoring target | Paired requests | Rules correct | Ollama correct |
|---|---:|---:|---:|
| ORION, new service and labelled class | 15 | 6 | 14 |
| CAIF, all annotated modification fields | 20 | 7 | 18 |
| Generated new service, complete request | 9 | 9 | 0 |
| Generated modification, complete request | 15 | 15 | 15 |

The model produced a schema-valid request for every paired input. It treated **all nine** generated requests asking whether existing coverage could support a new service as modifications. This sends a request to the wrong decision path even when every JSON field validates. All nine share a wording family, so the count measures a systematic failure on that family. The automatic fallback accepts valid model output and therefore misses this error. This case needs an explicit decision before using automatic routing in the end-to-end study.

On CAIF, Ollama recovered the metric, operation, value and deadline in 20/20 cases. Both remaining errors involved the service and cell identifiers (one three-turn and one five-turn conversation). Rules rejected 8/20 and recovered the deadline in 9/20 overall. For example, in `2shot/sla_slice_94` the rule parser left the deadline absent when the user expressed it as half an hour. Admission would fill the same 30 minutes from the operator default, which would give the deadline incorrect provenance. On ORION the rule parser rejected nine requests in the paired sample. The model assigned the wrong class to one request.

Across the full public collections, rules returned the labelled kind and class in 48/100 ORION cases (50 rejections) and all annotated fields in 246/500 CAIF cases (196 rejections). Rules matched 24/24 generated development requests. See [field counts](etapa6-fields.csv) for the numerator and denominator of every scored field. The full project test suite passed 363 tests.

## Reproduction

```sh
uv run python scripts/stage6_report.py rules > /tmp/stage6-rules.jsonl
uv run python scripts/stage6_report.py ollama > /tmp/stage6-ollama.jsonl
uv run python scripts/stage6_report.py rules --full > /tmp/stage6-census.jsonl
uv run python scripts/stage6_report.py table /tmp/stage6-rules.jsonl /tmp/stage6-ollama.jsonl /tmp/stage6-census.jsonl
```

The public corpora are read from local data. Each JSONL row contains the source ID, stratum or family, field-level correctness, rejection status and exact match. Public request text stays in the source files. The Ollama model used for the run has digest prefix `7cdf5a0187d5` (Q4_K_M).

## Operator questions for the subsequent validation

1. For a service with shared isolation, how much longer would you wait to give a tenant its own slice, compared with using an existing slice?
2. For a service with logical isolation, how many additional deployment minutes would justify the same change?

In both questions, hold QoS, resource use and third-party risk fixed. With equal criterion weights and the 90-minute time scale, 9 minutes corresponds to an isolation-value increment of 0.10. Ask for the operator's trade-off before showing that PoC value. Operator responses and expert labels belong to the subsequent validation.
