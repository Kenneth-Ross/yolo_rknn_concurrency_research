# P2 decoder optimization and ordered-stream evaluation

## Implementation and correctness

`p2_post.hpp` finds each anchor's best finite class logit first and computes its sigmoid once, retains the existing 300-anchor score selection, then computes all four class scores and decodes box coordinates only for selected anchors. It retains sigmoid-based comparisons (including floating-point ties), the original two-stage top-300 selection, class scores, clipping, and thresholding. No NMS is added. For 34,000 anchors and four classes this reduces sigmoid evaluations from up to 136,000 to at most 35,200 per frame and avoids materializing full-resolution decoded boxes and scores. `p2_post_reference.hpp` preserves the old implementation; `test_decoder.cpp` compares outputs exactly across random, tied, nonfinite, and threshold cases on both host and Orange Pi.

On the Orange Pi, both versions produced byte-identical prediction CSVs for all 689 FSOCO test images at confidence 0.001. Their predictions were also byte-identical for the full 3,600-frame replay at confidence 0.25. The 535-image deduplicated audit subset has 8,507 known-class and 640 unknown-class targets; strict metrics are 84.37% mAP50 and 57.93% mAP50–95, identical to the reference. At confidence 0.25 and IoU 0.5, recall for objects smaller than 32² at model input scale was 6,306/7,913 = 79.69%. The subset removes exact training/validation and internal test duplicates, but is not an independent-track validation; unknown targets can still affect strict precision. See `fsoco-rknn-opt-metrics.json` and `fsoco-rknn-opt-size.json`.

## Matched 60 FPS replay

One baseline and one optimized trial, sequentially, on RK3588, 60 seconds of 60 FPS publication and three RKNN contexts pinned to separate NPU cores; preallocated I/O, 20 warmups per context, FIFO dispatch, ordered output, no frame drops. Both use identical instrumented code apart from the decoder. Replay uses the same predecoded/letterboxed acceleration-video frames used in earlier benchmarks, with 640×640 RGB tensors already available in shared storage; this is not live camera acquisition, video decoding, or network latency. Publication timestamps begin frame-age measurement. Ordered output includes detection serialization to the local CSV, but excludes display/ROS/network publishing.

| Metric | Original decoder | Optimized decoder |
| --- | ---: | ---: |
| Published / ordered frames | 3,600 / 3,600 | 3,600 / 3,600 |
| Actual publication rate | 60.00 FPS | 60.00 FPS |
| Completion rate, first publication through final drain | 45.32 FPS | 49.64 FPS |
| Completion rate during publication | 45.03 FPS | 49.56 FPS |
| One-second completion rates during publication, p05 / median / p95 | 40 / 46 / 49 FPS | 47 / 50 / 52 FPS |
| Mean decoder stage | 6.88 ms | 1.87 ms |
| Decoder stage p95 / p99 | 12.10 / 12.44 ms | 2.90 / 2.98 ms |
| Mean blocking RKNN run call | 58.19 ms | 58.28 ms |
| Frame age mean | 10,290 ms | 6,314 ms |
| Frame age p95 / p99 | 18,657 / 19,331 ms | 11,904 / 12,402 ms |
| Peak waiting queue at publication | 896 | 624 |
| Waiting queue p95 / p99 at publication | 853 / 887 | 593 / 618 |
| Outstanding at final publication | 899 | 627 |
| Drain after final publication | 19.46 s | 12.54 s |
| Producer publications over one frame period late | 0 | 0 |

Frame-age percentiles include the linearly growing backlog, so they describe these finite 60-second trials rather than steady-state real-time latency. At 60 FPS both systems are unstable over this run: retaining all frames increases their age and queue; no finite steady-state latency is established. Each column is one trial, not a confidence interval; the observed 9.5% end-to-end throughput increase and 73% reduction in average decoder time should not be generalized without repeats. Baseline input-copy outliers and worker CPU placement also differ across trials. RKNN run-call wall time includes driver/runtime synchronization and should not be interpreted as pure NPU execution time.

## Telemetry

A sidecar sampled CPU frequency, `/proc/stat`, all thermal zones, and NPU devfreq every 0.5 seconds. The worker recorded its CPU at decode entry and exit. The aggregate CPU utilization over all eight logical CPUs averaged 7.7% baseline and 4.8% optimized. CPUs 0–3 sampled at 1.8 GHz and 4–7 at 2.352 GHz; optimized decoder mean by execution CPU was approximately 2.77–2.88 ms on CPUs 0–3 and 0.77 ms on CPUs 4–7 (placement was not fixed). Sampled NPU frequency was 1.0 GHz throughout; NPU thermal sensor peaked at 32.4°C baseline and 33.3°C optimized. No NPU frequency reduction was observed in these short runs; this does not establish long-duration thermal stability.

The NPU devfreq `load` field read `100@1000000000Hz` in every sample and continued to read that after inference stopped. It is therefore not a validated utilization metric and must not be interpreted as 100% NPU utilization. The telemetry is sampled system-wide, not per-process attribution. CSV logs, summaries, sampler, stream driver, and instrumented C++ are in this directory (`paired-*`, `telemetry.py`, `analyze_telemetry.py`, `producer_telemetry.py`, `ordered_telemetry.cpp`).

The historical raw CSV files and scripts referenced above are not included in this repository.
