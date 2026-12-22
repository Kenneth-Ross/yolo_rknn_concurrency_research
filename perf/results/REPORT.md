# Live P2 timing capture

One 45-second instrumented run on the Orange Pi with three workers, a live Zenoh camera stream and a Foxglove TCP connection. The analysis excludes the first five seconds and uses outputs ordered between seconds 5 and 40: 1,814 frames across 34.96 seconds. The current ordered output and drop-new admission policy were preserved. Observations describe this run, not a controlled comparison or a guarantee for future workloads.

| Measured stage | Mean | p95 |
| --- | ---: | ---: |
| Receive and admission | 0.62 ms | 1.71 ms |
| Input queue | 42.97 ms | 55.21 ms |
| Copy into NPU input | 0.34 ms | 0.53 ms |
| Blocking `rknn_run` call | 55.79 ms | 59.90 ms |
| CPU decoder | 1.74 ms | 3.59 ms |
| Result channel and ordered wait | 0.26 ms | 1.01 ms |
| Annotation and SDK log calls | 0.94 ms | 2.55 ms |
| **Receive to SDK log return** | **102.66 ms** | **116.67 ms** |

Worker overhead averaged 0.003 ms. The output rate was 51.86 FPS. Counter snapshots show 1,812 admitted, 283 dropped and zero invalid frames during the window; counters are asynchronous snapshots, so the admitted difference does not exactly equal the 1,814 selected outputs. Mean observed outstanding count was 5.67 of the maximum six. Worker 0, 1 and 2 busy fractions were approximately 99.96%, 99.98% and 99.97% respectively, measured as worker start to `detector_run` return over the interval; they do not measure hardware NPU utilization and exclude time blocked after return. Sample clipping makes these estimates approximate. A single read after the capture reported NPU frequency at 1 GHz, which does not establish its frequency throughout the capture.

The blocking `rknn_run` interval includes RKNN runtime/driver synchronization; it is not a direct measure of NPU execution alone. The input-queue interval begins just before the frame is sent to the worker channel, so includes channel dispatch. The result-wait interval includes channel transfer and waiting for earlier results. Capture starts at the Zenoh subscriber callback, not camera exposure; SDK log return is not client delivery. Durations and busy fractions reflect instrumented behavior and include profiler overhead. The trace writer has a bounded queue; missing/overflowed rows are reported and the analyzer rejects gaps.

**Correction to the earlier discussion:** the ~28 ms benchmark age cited in the conversation was for the stock model, not this P2 model. The P2 benchmark's later optimized-decoder run measured a mean blocking RKNN call of 58.28 ms with three contexts, and 49.64 FPS including drain, under a different no-drop replay workload. The current 55.79 ms call and 51.86 FPS therefore resemble the prior P2 results rather than demonstrating that live Zenoh doubled a 28 ms P2 inference. See [`DECODER_OPTIMIZATION.md`](../../benchmark_reports/DECODER_OPTIMIZATION.md) for that benchmark's details and limitations.

The aggregate latency graphic is a stage-duration flame graph, not a sampled CPU call-stack flame graph. The worker timeline displays real concurrent intervals; positions of the native copy/run/postprocess subdivisions are reconstructed backwards from the detector return using their measured durations. Both show elapsed wall time, not CPU time or hardware occupancy.
