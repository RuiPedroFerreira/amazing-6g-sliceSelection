# Stage 6 · English intent translation

The translator reads an English request or an ordered sequence of English user turns and returns the existing `IntentRequest`. A new service may ask to reuse coverage. It still enters matching as a new service. An existing-service change carries the target, optional cell, metric, operation, value and optional deadline. Both paths use English field names, enum values, validation messages and default-value provenance.

## Revision of 9 December 2026

This revision checks the translators at `b47b271`, with the eMBB reference source cited in `2a5a4fe` and the API client in `bb8c20b`. It uses the same requests, labels and evaluation clock as the earlier tables. The new data calibration of stages 3–5 does not reach this stage: the translators read only the zone catalogue and the intent datasets.

| All labelled fields correct | Requests | Rules | Sonnet 5.5 auto, stage 7 archive | Archive replayed by current translator | Sonnet 5.5 auto, live rerun |
|---|---:|---:|---:|---:|---:|
| ORION new service and class | 15 | 6 | 15 | 15 | 15 |
| CAIF annotated change | 20 | 19 | 18 | 18 | 19 |
| Generated placement | 9 | 9 | 3 | 3 | 3 |
| Generated modification | 15 | 15 | 15 | 15 | 15 |
| Admission briefs | 12 | 5 | 8 | 8 | 9 |
| **Total** | 71 | **54** | **59** | **59** | **61** |
| Complete request, fully labelled subset | 36 | 29 | 26 | 26 | 27 |
| Assumption metadata correct (new services with full NEST) | 21 | 14 | 18 | 18 | 17 |
| Rejections | 71 | 10 | 2 | 2 | 1 |

- **Rules.** The current parser matches 54/71 requests, up from the 50/71 of the last documented check. The four extra requests are CAIF conversations that now carry the deadline as written (for example “half an hour” in `2shot/sla_slice_94`). The identifier case `5shot/sla_slice_72` was already counted in the 50/71. On the complete public collections the rules match 360/500 CAIF cases (113 rejections), up from 311/500, and 48/100 ORION cases (50 rejections), unchanged.
- **Archive replay.** The stage 7 Sonnet responses (`etapa7-sonnet/`, translator `b521207`) were fed to the current translator in their original order. Every request kept its archived result field by field, none needed the rules fallback, and the translator asked for exactly the archived sequence of model calls. In five new services the reported source of the eMBB reference throughput changed to ITU-R M.2410, which the labels share. The replay checks the post-processing of valid model responses, such as resolving areas and identifiers. It does not check the model's answers to the current prompts.
- **Live rerun.** Rebuilding the 140 archived calls with `b521207` and with the current code shows different instructions in 34 of the 71 requests, mainly the resolved coverage now added to the prompt. The JSON schema sent to the API is the same in all 140 calls: the mandatory-start flag did not exist at `b521207` and the current code removes it. The replay therefore does not show how the model answers the current prompts. The live rerun used `api-auto`, `claude-sonnet-5-5`, medium effort, once per request, on 9 December 2026. It matched 61/71. CAIF `2shot/sla_slice_39` and `brief-01` became correct. The two gains are not attributed to the new prompt: in `2shot/sla_slice_39` the answer changed from clarify to modify at the initial classification, whose instructions were unchanged, so run-to-run variation of the model is a sufficient explanation. CAIF `2shot/sla_slice_61` again routed to clarification. In generated modification `test-3-0` the model returned a clarification at extraction; automatic mode used the rules, which matched the request. Median time was 2.6 s per request. These remain development results on requests that guided the corrections.

The tables below are dated historical comparisons. Sonnet with the rules fallback remains the reference engine. The independent scenarios are the place to test translation on requests that did not guide the corrections. [Rules: paired](etapa6-revision/rules-test.jsonl), [admission](etapa6-revision/rules-admission.jsonl), [census](etapa6-revision/rules-census.jsonl) · [Replay](etapa6-revision/sonnet-replay-test.jsonl), [admission](etapa6-revision/sonnet-replay-admission.jsonl) · [Live rerun](etapa6-revision/sonnet-live-test.jsonl), [admission](etapa6-revision/sonnet-live-admission.jsonl)

To repeat the replay, from `scripts/`: `uv run python stage6_replay.py test ../reports/etapa7-sonnet/test.jsonl out.jsonl` (and `admission`).

## Running the translators

```sh
echo 'Raise the downlink throughput by 5% on slice 1 in cell 1 within 10 minutes.' |
  uv run python -m slicesel.intent --engine rules --at 2030-01-02T10:00:00Z
```

This produces `kind=modify`, `target_slice_id="1"`, `target_cell_id=1`, `metric=dl_throughput_mbps`, `change_type=increase_percent`, `value=5` and `deadline=PT10M`. A missing deadline stays absent for the operator default at admission. For new services, the reference NEST completes missing requirements and records their sources. A named zone resolves against the Milan catalogue. The default window starts at the supplied request time. The CLI uses the current UTC time when `--at` is omitted.

`--engine ollama` calls the local `qwen2.5:14b` through the Ollama chat API with temperature 0, seed 606 and a JSON schema. The prompt retrieves matching zone, service-class and attribute definitions from the local catalogue. The model first classifies the requested outcome from all turns as `new`, `modify` or `clarify`. It then extracts the fields. On a disagreement, a named modification can be confirmed when the rules independently recover the same target, cell, metric, operation and value. Conflicting change details require clarification. For other disagreements the model rereads the original turns once with a schema restricted to the classified type, in standalone and automatic mode alike. Routine translation takes two model calls. A scoped reread takes a third. An unresolved intent at classification returns an English clarification after one call.

A new tenant can ask to use a named host. An instruction to change that host's throughput, latency or device count is a modification. Both translators ground literal scope identifiers in the user turns before validation. Since `1c2dd93`, automatic mode uses the rules only when the model fails (transport, invalid output or rejected extraction), labelling the result `engine=rules`. Before, it accepted a matching rules translation on any type disagreement; the results up to `83fdaad` below use that earlier behaviour. The rules fallback must respect the established type. If the model is unavailable before classification, automatic mode can use rules alone.

## Evaluation design

- The paired evaluation has 15 ORION intents (five per labelled type), 20 CAIF conversations (four at each length from one to five turns), nine generated new-service requests and 15 generated modifications. Both engines saw the same 59 inputs with a fixed request clock. The standalone Ollama column includes field extraction by the model. The auto column counts results from the engine actually selected. The rule parser also ran on all 100 ORION and all 500 CAIF records.
- The paired public sample uses seed 607 after excluding the seed-606 pilot texts within each stratum and collapsing identical inputs within the stratum. The pilot informed the use of schema-constrained generation. The literal-scope handling was refined during integration. These figures describe a development-stage comparison. The small public sample limits precision.
- The 24 generated cases in the original comparison include nine requests from a single placement template and 15 modification requests. During development the nine placement cases guided changes to the routing prompt and identifier recognition. Their scores measure the repaired behaviour on a known family. The CLI keeps the historical split name `test` for reproducibility.
- ORION labels service class only, so a correct result means that the translator returned a new service of that class. CAIF compares all seven annotated fields, including the deadline and both target IDs. It exercises paraphrases and multi-turn assembly of two distinct expected modifications. Generated cases compare the complete structured request, including priorities, missing fields and provenance. Rejections count as incorrect in every labelled field. The evaluation ends at translation.

## Development results on the original 59 requests

The baseline in commit `0c42c2d` routed all nine generated placement requests to modification. The same 59 inputs were rerun after the routing change, with the original sampling seed, labels and fixed request time. The nine placement cases comprise one family that informed the repair. The separate live contrast checks assert the request kind for three additional placement prompts, the target and change for three named modifications, and clarification for two incomplete changes.

| Labelled outcome | Requests | Rules exact | Previous Ollama exact | Current Ollama exact | Auto exact |
|---|---:|---:|---:|---:|---:|
| ORION new service and class | 15 | 6 | 14 | 14 | 14 |
| CAIF annotated change | 20 | 14 | 18 | 19 | 19 |
| Generated placement, development family | 9 | 9 | 0 | 1 | 9 |
| Generated modification, complete request | 15 | 15 | 15 | 15 | 15 |

Both the standalone model and automatic mode routed all 59 requests to the labelled kind, including all 35 modifications. **The 9/9 complete placement requests are a development result from the rules parser.** Rules already matched all nine before the repair. On these inputs the model classified the outcome as `new` and initially extracted a modification. Automatic mode detected that conflict and accepted the matching rules translation in all nine cases. On its own, Ollama recovered the complete request once. Six outputs had an incorrect downlink rate and seven had incorrect assumption metadata. These counts overlap.

Automatic mode matched every labelled field on 57/59 requests. The two errors came from Ollama: the service class for ORION 78 and the slice and cell identifiers for CAIF `5shot/sla_slice_72`. A separate live run of all three modes reproduced the reported counts with model digest `7cdf5a0187d5`. The reproduction commands below invoke Ollama directly for both model-based modes. Each automatic result records the engine that supplied it.

Across the full public collections, rules returned the labelled kind and class in 48/100 ORION cases (50 rejections) and all annotated fields in 296/500 CAIF cases (142 rejections). On the paired CAIF sample, rules recovered the deadline in 15/20 cases. In `2shot/sla_slice_94`, for example, the rule parser left the deadline absent when the user expressed it as half an hour. Admission would fill the same 30 minutes from the operator default, giving the deadline incorrect provenance. The rules now recognize change expressions such as “uplift” and explicit identifier phrases such as “slice is ID 1” across turns. See [field counts](etapa6-fields.csv) for every scored field.

All 387 tests passed with local Ollama inference enabled, including the eight English contrast checks. In the three modification checks the assertions cover the target, metric, operation and value as well as the request kind.

## Held-out evaluation on admission briefs

The 12 English briefs and their expected explicit requirements were committed in `3b947c2` before inspecting the translator for this evaluation. They use separately written messages from a prospective tenant seeking admission, with four requests per service class. Five requests span two turns. They cover named zones and literal cells, a proposed host, inferred service classes, an explicit booking window, priorities and an omitted location. The translations were produced by the version at `c7c357f`. The evaluation uses the frozen references without subsequent tuning of either translator.

For each brief the evaluator expands the fixed labels with the standard NEST defaults and catalogue zone cells at the same clock used in the original evaluation. It checks the entire request, including the list of assumed fields and their sources. A rejection counts as an error. Each mode received the same 12 inputs in the same order. Standalone Ollama and automatic mode ran separately against the local model. Each column reports its own live outputs. Individual field differences can therefore arise even when both runs use Ollama.

| Held-out outcome | Rules | Standalone Ollama | Automatic |
|---|---:|---:|---:|
| Routed to new service | 12/12 | 12/12 | 12/12 |
| Exact default-field provenance (`nest.assumed`) | 5/12 | 6/12 | 5/12 |
| Exact complete request | 4/12 | 5/12 | 4/12 |
| Rejections | 0/12 | 0/12 | 0/12 |

Automatic mode accepted ten Ollama extractions (four exact) and two rules extractions (neither exact). In `brief-01` and `brief-02` the rules supplied the default device count of 100 despite explicit counts of 16 cameras and eight controllers. In `brief-09` all three modes scored the area incorrectly: the shared cell-list parser read the subsequent device count of 125 as a third cell after 601 and 602.

The 12/12 routing result extends to this new family. The 4/12 complete automatic requests show why the stage 7 case study should display the extracted requirements and assumptions alongside the English input before interpreting a ranking. These twelve authored admission cases cover new services only. The results describe this family and do not estimate accuracy across operator traffic. [Frozen prompts and labels](../scripts/evaluation/stage6_admission_briefs.json) · [Rules scores](etapa6-admission/rules.jsonl) · [Standalone scores](etapa6-admission/ollama.jsonl) · [Automatic scores and engine attribution](etapa6-admission/auto.jsonl)

## After the cell-list and automatic-mode fixes

Commit `1c2dd93` made two changes prompted by the admission briefs:

- **Cell lists:** the number after "cell(s)" is always a cell. A later number ends the list when it is a decimal or is followed by a unit or by a device noun, possibly after one modifier ("20 mobile devices"). Items joined by "and" continue the list; a comma after an "and" item closes it. If the text names cells but no cell can be read, the translator asks for clarification instead of applying the scenario area. The parser is shared by both engines. Two earlier versions of this fix had regressions: `1c2dd93` dropped the last cell before an unforeseen word ("cells 601 and 602 during the event" gave [601]), and `da94a2a` read "In cell 4088 users need…" as no cell, so the request silently received all 131 scenario cells; it also stopped "cells 601 and 602 and 603" at 602 and accepted 20 in "cells 601, 602, 20 mobile devices". The tests now run 15 such sentences through the rules, the standalone model and automatic mode, and check the area of the NEST handed to admission and that it is not marked as assumed. The complete rules outputs on the 660 requests evaluated (public census, briefs and generated families) are identical before and after the last version.
- **Automatic mode:** on a disagreement between the classified type and the extraction, it runs the same scoped re-extraction as the standalone model, instead of accepting the rules translation. The rules remain the fallback when the model fails.

All 59 development requests and the 12 briefs were rerun live in the three modes with the same model digest (`7cdf5a0187d5`).

| Complete request correct | Requests | Rules | Standalone Ollama | Automatic | Automatic before (`83fdaad`) |
|---|---:|---:|---:|---:|---:|
| ORION new service and class | 15 | 6 | 14 | 14 | 14 |
| CAIF annotated change | 20 | 14 | 19 | 19 | 19 |
| Generated placement, development family | 9 | 9 | 0 | 0 | 9 |
| Generated modification | 15 | 15 | 15 | 15 | 15 |
| Admission briefs | 12 | 5 | 5 | 5 | 4 |

- **Automatic mode is now the standalone model with a fallback.** Automatic and standalone mode produced the same results in every evaluated field: automatic mode used Ollama in all 71 requests. Its development total falls from 57/59 to 48/59, because the earlier 9/9 on the placement family came from the rules. The standalone model gets the routing of those nine requests right but none of their complete NESTs: the downlink rate is wrong in seven and the assumption metadata in all nine. In stage 7 the reason for automatic mode is availability when the model fails; a valid NEST with a wrong rate reaches admission in both modes.
- **Admission briefs:** brief-09 is now correct in all three modes. Rules reach 5/12. In automatic mode brief-01 now keeps the model's 16 devices, but the model recorded incorrect assumption metadata in this run.
- **Run-to-run variation.** The result varied by one request between runs. On the 12 briefs, three runs of the standalone mode at the current commit coincided in the evaluated fields, and a rerun at `83fdaad` diverged on brief-01, which was exact in the run committed at `83fdaad`. So the brief-01 result can change with the same code; the cause of the variation is not established. The evaluator stores per-field correctness, not the returned values, so these comparisons cover the evaluated fields only. Differences of one request between runs are within the observed variation.
- **Rules and model fail on different requests.** Rules are correct on briefs 05, 07, 08, 09 and 12; the model on 04, 05, 07, 09 and 12. The model misses explicit device counts for nouns such as controllers and sensors (02, 06), invents or misses priorities (03, 08, 10) and reports explicit values equal to the default as assumed (08, 10). Rules miss device counts for any noun outside their list and the rates in brief-04.
- **The briefs are no longer held out.** They guided these two fixes. Choosing between models or engines now needs a new family written and labelled before inspecting any output.

Results: [admission briefs](etapa6-admission-v2/) · [development field counts](etapa6-fields-v2.csv). The earlier files (`etapa6-admission/`, `etapa6-fields.csv`) are kept for the comparison. All 404 tests pass with local Ollama inference enabled.

## Anthropic API engine compared with the local model

Commit `cb02c75` added a second engine that calls the Anthropic API with the same prompts, schema and routing; only the model call changes. The current models refuse sampling parameters, so the API runs with a fixed `effort` (medium) and no temperature. The schema sent to the API has its references expanded and the constraints it does not accept removed; pydantic still validates the full schema. The server-side model fallback was enabled. The saved traces contain no server-side fallback event. Each result now stores the returned values, the raw model responses and the time per request.

The 59 development requests and the 12 admission briefs were run once per engine and mode on 7 December 2026: `claude-opus-5-5` and `claude-sonnet-5-5` through the API, `qwen2.5:14b` through local Ollama (digest `7cdf5a0187d5`), and the rules. **None of these 71 requests is held out**: the development set and the briefs both guided changes to the translator. The table is descriptive. Independent validation uses a third family written and labelled before running the models.

| All labelled fields correct | Requests | Rules | Qwen | Qwen auto | Sonnet 5.5 | Sonnet 5.5 auto | Opus 5.5 | Opus 5.5 auto |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ORION new service and class | 15 | 6 | 14 | 14 | 15 | 15 | 15 | 15 |
| CAIF annotated change | 20 | 14 | 19 | 19 | 18 | 18 | 19 | 19 |
| Generated placement | 9 | 9 | 0 | 0 | 3 | 3 | 3 | 3 |
| Generated modification | 15 | 15 | 15 | 15 | 15 | 15 | 15 | 15 |
| Admission briefs | 12 | 5 | 5 | 5 | 8 | 8 | 7 | 7 |
| **Total** | 71 | 49 | 53 | 53 | **59** | **59** | **59** | **59** |
| Complete request, fully labelled subset | 36 | 29 | 20 | 20 | 26 | 26 | 25 | 25 |
| Assumption metadata correct (new services with full NEST) | 21 | 14 | 5 | 5 | 15 | 16 | 13 | 11 |
| Rejections | 71 | 10 | 0 | 0 | 1 | 1 | 1 | 0 |
| Median seconds per request | | 0.0 | 5.5 | 5.7 | 3.2 | 3.0 | 3.8 | 3.9 |

- **Both API models match all labelled fields on six more requests than Qwen** (59 against 53): all 15 ORION classes, 3 of the 9 placement requests instead of 0, and 7–8 of the 12 briefs instead of 5. They also record the assumed fields correctly much more often (11–16 of 21 against 5). Sonnet 5.5 loses one CAIF conversation (`2shot/sla_slice_61`), which it routes to clarification.
- **Opus 5.5 is not better than Sonnet 5.5 here.** It omits explicit values more often: the 99.95 % availability in three placement requests, the uplink rate and device count in brief-09, and the availability in brief-10. Its two rejections (test-1-0 in standalone mode, ORION 41 in automatic mode, where the rules then answered) did not repeat when rerun; their cause was not recorded, and the engine now records the stop reason before rejecting.
- **Priorities and identifiers.** The API models often omit the priorities block. An expressed deployment-time preference can disappear, and a critical isolation preference can become a dedicated-isolation requirement. All three models yield the final target `one` in CAIF `5shot/sla_slice_72`. Their drafts differ. Sonnet returned the expected `1`, Opus returned `one`, and Qwen returned `slice one`. Shared identifier grounding overwrites Sonnet's correct value. No engine completes briefs 03, 06 or 11.
- **Run-to-run variation.** The standalone and automatic runs differed on the final evaluated values in one request for Sonnet and three for Opus. The recorded model responses differed on six and nine requests respectively after parsing their JSON. Opus automatic mode used the rules on ORION 41. The two Qwen runs in the same server session agreed on all 71 requests at both levels.
- **Privacy:** with the API engine the requests leave the operator's infrastructure (declared assumption in CLAUDE.md). The stored results contain the model's JSON outputs and per-field scores, not the ORION request texts.

ORION checks the request kind and service class, and CAIF checks the annotated change fields. The 36 fully labelled cases are the generated requests and admission briefs. The operational selection for stage 7 is recorded below. [Recorded responses](etapa6-api/) · [Independent evaluation protocol](../scripts/evaluation/stage6-independent-family.md)

### Development check after the identifier and priority corrections

The shared translator now reads spoken slice and cell numbers such as “slice one” and “cell one” in modification requests. In CAIF `5shot/sla_slice_72`, rules and live Qwen matched all seven annotated fields. Replaying the archived Sonnet and Opus responses through the corrected translator also matched all seven. This replay measures the identifier correction using the original drafts.

On the 71 development requests, the rules gained that one case (50/71). On the complete CAIF census, 15 cases changed from incorrect to correct, taking the rules from 296/500 to 311/500. ORION stayed at 48/100. The table above records the earlier evaluation.

The shared extraction prompt in `45b14b2` distinguishes decision preferences from numeric service priority and the requested isolation level. On a live run of the nine generated placement requests, Qwen recovered all six expressed preferences. Deployment time was high in 3/3 cases (also 3/3 in the archived run), and isolation was critical in 3/3 (previously 0/3). In those three cases Qwen also produced a dedicated isolation requirement that the user had not requested. The complete request score remained 0/9. These requests were used during prompt development. The independent family stays with its reviewers until the translator is fixed for engine selection.

## Reference engine decision

Stage 7 uses `claude-sonnet-5-5` with medium effort and the existing rules fallback. The operator opted to select a reference from the available development evidence. Sonnet and Opus both matched all labelled fields on 59/71 requests. Sonnet matched 26/36 fully labelled requests, Opus 25/36 and local Qwen 20/36. Rules led that subset at 29/36 and remain a baseline. Standalone median latencies were 3.2 s for Sonnet and 3.8 s for Opus. The comparison predates the latest prompt changes. Independent engine validation remains future work; the third family can be used to revisit this operational choice.

### Live check of the stage 7 configuration

The stage 7 run used `api-auto`, `claude-sonnet-5-5`, medium effort, and the translator at `b521207` (including the prompt and identifier changes in `45b14b2`). Each of the 71 known requests was evaluated once. The columns below compare this run with the archived **automatic** Sonnet run. They use the same request IDs, labels and evaluation clock.

| Measure | Earlier run | Stage 7 run |
|---|---:|---:|
| ORION kind and service class | 15/15 | 15/15 |
| CAIF annotated change | 18/20 | 18/20 |
| Generated placement, complete request | 3/9 | 3/9 |
| Generated modification, complete request | 15/15 | 15/15 |
| Admission briefs, complete request | 8/12 | 8/12 |
| All labelled fields correct across all requests | 59/71 | 59/71 |
| Complete request on the fully labelled subset | 26/36 | 26/36 |
| Assumption metadata on fully labelled new services | 16/21 | 18/21 |

Sonnet returned 69 structured requests. Two CAIF requests were routed to clarification. The rules supplied zero responses and the traces recorded zero server-side model substitutions. The median time was 2.93 seconds per request. CAIF `5shot/sla_slice_72` became correct; `2shot/sla_slice_39` changed from correct to clarification, and `2shot/sla_slice_61` again required clarification. In the nine generated placements, the six incomplete requests each missed only the expressed decision priority. These are development results. [59 paired requests](etapa7-sonnet/test.jsonl) · [12 admission briefs](etapa7-sonnet/admission.jsonl)

To repeat the two live API runs from the project root:

```sh
uv run python scripts/stage6_report.py api-auto --model claude-sonnet-5-5 --split test
uv run python scripts/stage6_report.py api-auto --model claude-sonnet-5-5 --split admission
```

## Reproduction

```sh
SLICESEL_TEST_OLLAMA=1 uv run pytest -q tests/test_ollama_routing.py
uv run python scripts/stage6_report.py rules > /tmp/stage6-rules.jsonl
uv run python scripts/stage6_report.py ollama > /tmp/stage6-ollama.jsonl
uv run python scripts/stage6_report.py auto > /tmp/stage6-auto.jsonl
uv run python scripts/stage6_report.py rules --full > /tmp/stage6-census.jsonl
uv run python scripts/stage6_report.py table /tmp/stage6-rules.jsonl /tmp/stage6-ollama.jsonl /tmp/stage6-census.jsonl /tmp/stage6-auto.jsonl
```

For the API engine use `api` or `api-auto` with `--model claude-sonnet-5-5` or `--model claude-opus-5-5`; the key is read from `~/.config/slicesel/anthropic_api_key` or `SLICESEL_ANTHROPIC_API_KEY`.

To reproduce the held-out experiment, run the three engines separately. The output files can be compared with the checked-in per-request results.

```sh
for engine in rules ollama auto; do
  uv run python scripts/stage6_report.py "$engine" --split admission > "/tmp/admission-$engine.jsonl"
done
```

The public corpora are read from local data. Each JSONL row contains the source ID, stratum or family, field-level correctness, rejection status and exact match. Public request text stays in the source files. The Ollama model used for the run has digest prefix `7cdf5a0187d5` (Q4_K_M).

## Operator questions for the subsequent validation

1. For a service with shared isolation, how much longer would you wait to give a tenant its own slice, compared with using an existing slice?
2. For a service with logical isolation, how many additional deployment minutes would justify the same change?

In both questions, hold QoS, resource use and third-party risk fixed. With equal criterion weights and the 90-minute time scale, 9 minutes corresponds to an isolation-value increment of 0.10. Ask for the operator's trade-off before showing that PoC value. Operator responses and expert labels belong to the subsequent validation.
