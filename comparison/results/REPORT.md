# Stock versus P2: matched live-frame replay

## Method

Captured 300 consecutive received, valid 640×640 RGB frames from the live Zenoh camera in 6.34 seconds. All 300 were byte-distinct; they are temporally adjacent frames from a short scene, not independent scenes. The capture was stored in temporary memory; no camera timestamps or ground-truth labels were available. Camera frames may already have been lost before or during capture.

Replayed the same 300 frames in the same order and repeated them at a target 60 FPS for 30 seconds per model, using a distinct Zenoh key and carrying a replay sequence as an attachment. Both trials used the same instrumented subscriber, three contexts pinned to separate NPU cores, bounded drop-new admission, ordered output, 0.25 confidence threshold, native annotation construction and trace recording. Stock ran first, P2 second. The replay producer ran on the Orange Pi and published via the configured Zenoh peer, so this is a controlled live-pipeline replay, not an unmodified end-to-end camera run. It includes producer load and is not randomized or replicated. A Foxglove connection may have reconnected during the restart; subscriber state was not held constant or logged per trial.

Each producer reported 1,800 publications in 29.99 seconds, with zero more than one frame interval late. The results below use replay IDs 300–1499, excluding the initial five seconds of published frames and the final five seconds. Full `rknn_run` wall time includes runtime and driver synchronization. Callback-to-log-return age excludes camera capture, transport before the subscriber, and downstream delivery. Counts are asynchronous trace snapshots. Trace sequences were consecutive and no trace buffer overflow was logged.

| Metric | Stock | P2 |
|---|---:|---:|
| Published results | 1,200 | 1,043 |
| Output FPS | 60.00 | 52.15 |
| Pipeline drops over sampled interval | 0 | 157 / ~1,200 (13.1%) |
| Invalid frames | 0 | 0 |
| Mean latency | 32.18 ms | 100.84 ms |
| p95 latency | 34.60 ms | 114.55 ms |
| p99 latency | 35.71 ms | 119.46 ms |
| Mean input queue wait | 0.04 ms | 41.80 ms |
| Mean blocking RKNN call | 30.61 ms | 55.66 ms |
| Mean CPU postprocess | 0.31 ms | 1.52 ms |
| Mean result/ordered wait | 0.05 ms | 0.25 ms |
| Worker 0/1/2 busy fractions | 61.7/62.4/62.9% | 99.9/99.7/100.0% |

Worker busy fractions are observed software intervals, not hardware NPU utilization. They are clipped to the analysis window and subject to boundary error. The trace's per-frame detection serialization happens after the SDK log timestamp but before the outstanding slot is released, so it can affect throughput and queueing; both models used the same instrumentation, though their differing detection counts can change its cost. Stock SHA-256: `3ab74db3c910e7d8662bee949e5a34f495527569a960489f126e383827333e77`; P2: `c92fa254bd10f4643f6a1adc579055a922ae10798dd80fb102295985686005fe`.

## Small predicted boxes

On replay IDs processed by both trials, deduplicated by original capture-frame index, all 300 captured frames are represented. Small means **predicted** bounding box area below 32² pixels in the 640×640 image. Predictions use confidence at least 0.25. Class-aware greedy matching uses IoU ≥0.5 and requires both predicted boxes to be small.

| Count over 300 frames | Stock | P2 |
|---|---:|---:|
| Small predictions | 6,384 (21.3/frame) | 9,293 (31.0/frame) |
| Matched between models | 5,926 | 5,926 |
| Unmatched by the other model | 458 | 3,367 |

These are predictions, not confirmed cones. Unmatched boxes may be true detections, false positives, duplicates, class differences, size-boundary effects, or box localization differences. Repeated observations of the same physical cone across adjacent frames are counted each time. Therefore these numbers do not establish recall, precision or the number of distinct physical cones. Human or ground-truth labels are required to decide whether P2's additional predictions justify its throughput cost. The earlier separate labeled FSOCO audit is documented at [`RESULTS.md`](../../benchmark_reports/RESULTS.md) and must not be substituted for labels on this replay.

Aggregated artifacts: `summary.json` and `comparison.png` / `.svg`. The raw capture, per-frame detections and process logs are not included. Use `comparison/analyze.py` to analyze traces collected in your environment; use `capture_replay.py` to collect or replay raw frames.
