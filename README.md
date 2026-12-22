# YOLO RKNN concurrency research

An RK3588 / Orange Pi research implementation for comparing a stock YOLO26n cone detector with a P2 variant. It consumes 640×640 raw RGB samples over Zenoh, runs up to three independently pinned RKNN contexts, emits results in input order and publishes images and native detection annotations to Foxglove.

The scheduler accepts at most six outstanding frames with three workers and drops new input when full. It records per-stage timing, worker assignment, queue depth and optional replay-frame identifiers without blocking on trace I/O. Results shown here are research measurements, not real-time guarantees.

## Results

A 60 FPS replay of the same 300 captured camera frames through each model produced:

| Metric | Stock | P2 |
| --- | ---: | ---: |
| Output FPS | 60.0 | 52.2 |
| Pipeline drops, ~1,200 samples | 0 | 157 |
| Mean result age | 32.2 ms | 100.8 ms |
| p95 result age | 34.6 ms | 114.6 ms |
| Small predicted boxes per captured frame | 21.3 | 31.0 |

Small boxes are predictions below 32² pixels, not labeled ground truth; higher counts do not prove higher recall. Frames were adjacent observations from one short scene and were replayed. See the [comparison report](comparison/results/REPORT.md), [summary data](comparison/results/summary.json), and [live P2 timing report](perf/results/REPORT.md) for methodology and caveats.

![Stock and P2 comparison](comparison/results/comparison.png)

![Live P2 latency stages](perf/results/latency-flamegraph.png)

The stage graphic is an aggregated elapsed-time breakdown, not a sampled CPU call-stack profile. The [worker timeline](perf/results/worker-timeline.png) shows overlapping jobs. The earlier [P2 decoder report](benchmark_reports/DECODER_OPTIMIZATION.md) and [labeled evaluation](benchmark_reports/RESULTS.md) provide separate historical context; their original trace files are not included.

## Build and run

Requirements: aarch64 Linux on RK3588, an installed Rockchip RKNN runtime and headers, OpenSSL development headers, Rust and Cargo, and a Zenoh publisher. The included `.rknn` models are pinned to the model hashes checked by the inference wrapper. Runtime compatibility depends on the RKNN toolkit and driver version; the documented experiments used RKNN runtime 2.3.2 and driver 0.9.7.

```sh
export RKNN_ROOT=/path/to/rknn-toolkit2/rknpu2/runtime/Linux/librknn_api
./build.sh
export ZENOH_ENDPOINT=tcp/192.0.2.1:7447   # replace with your Zenoh peer
export FOXGLOVE_BIND_ADDR=127.0.0.1         # or the board's Tailscale address
export ZENOH_KEY=car/camera/front/rgb
P2_MODEL=models/p2-hybrid.rknn ./target/release/live-p2
# Or run the stock detector:
P2_MODEL=models/stock-hybrid.rknn ./target/release/live-p2
```

`build.sh --offline` is available if dependencies are already cached. The input must be exactly 1,228,800 tightly packed RGB8 bytes per sample; the default Zenoh endpoint is loopback. Configure your real peer explicitly. The Foxglove server binds to port 8765 on `FOXGLOVE_BIND_ADDR`, which defaults to loopback. Add `/p2/image` and `/p2/annotations` to an Image panel. Labels are `b`, `y`, `ol` and `os` for blue, yellow, large orange and small orange. Image and annotations use the board's receive timestamp; camera and upstream transport delay are not measured.

The RKNN binaries are supplied to reproduce this particular experiment; they are platform/runtime-specific. Models and code depend on third-party tooling and datasets; consult the applicable Ultralytics, RKNN and dataset licenses before redistribution or use. No license is granted here for third-party dependencies.

## Collect and inspect traces

```sh
P2_MODEL=models/p2-hybrid.rknn P2_TRACE_PATH=stage-trace.csv P2_TRACE_SECONDS=45 \
  ./target/release/live-p2
MPLCONFIGDIR=/tmp/p2-mpl python3 analyze_trace.py stage-trace.csv --start 5 --end 40 --output perf/local
```

Matplotlib is required for plots. The trace period starts after RKNN initialization and Zenoh session setup. Tracing records detections and optional replay IDs; the bounded writer reports dropped trace rows. The analyzer rejects missing sequence rows. Trace output is not subscriber delivery latency. `capture_replay.py` requires `eclipse-zenoh` Python bindings; it can capture raw frames or replay them with sequence attachments. `comparison/analyze.py` compares two trace files on matching replay IDs. Raw camera frames, per-frame detection traces and private network configuration are intentionally excluded.
