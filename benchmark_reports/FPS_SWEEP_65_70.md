# Ordered no-drop replay at 65 and 70 FPS

## Setup

The Orange Pi 5 Pro ran a single paced producer for 60 seconds per configuration and an ordered C++ dispatcher with two or three independent RKNN contexts pinned to separate cores. Every frame was retained; outputs were emitted in input order after NMS-free top-k and box mapping. Each context used preallocated buffers and 20 warmup inferences before publication began. The same 120 predecoded, letterboxed 640×640 RGB video frames were looped. This is not a physical 65/70 FPS camera: the frames come from a roughly 30 FPS source and exclude camera exposure, decoding, network, producer-side pixel transfer and downstream subscriber delivery. Ordered result timestamps are taken after writing to a buffered file stream, not after flushing or downstream receipt.

The test order was 65 FPS/two contexts, 70/three, 65/three, 70/two. Each was run once, so the four samples do not characterize run-to-run variability. Producer and consumer sequence IDs and publication timestamps were verified, as were counts and absence of invalid output boxes. Each configuration produced detections exactly matching the previous single-context baseline for the corresponding repeated source frames.

## Results

| Input | Contexts | Frames in / out | Completed FPS including drain | Mean age | p95 | p99 | Max age | Max waiting after dispatch | Max outstanding | Drain after input |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 65 FPS | 2 | 3,900 / 3,900 | 64.99 | 28.75 ms | 32.10 ms | 34.65 ms | 73.32 ms | 0 | 5 | 0.026 s |
| 65 FPS | 3 | 3,900 / 3,900 | 64.99 | 28.57 ms | 31.39 ms | 31.76 ms | 50.59 ms | 0 | 4 | 0.027 s |
| 70 FPS | 2 | 4,200 / 4,200 | 68.28 | 592.46 ms | 1,496.22 ms | 1,545.79 ms | 1,566.45 ms | 107 | 110 | 1.525 s |
| 70 FPS | 3 | 4,200 / 4,200 | 69.99 | 28.41 ms | 31.53 ms | 31.93 ms | 51.39 ms | 1 | 4 | 0.026 s |

Age is publication to ordered buffered result. The max waiting column counts frames already published and still unassigned immediately after a worker claims a frame. Outstanding includes waiting, in-flight and completed-but-not-emitted frames. No producer publication was more than one nominal frame interval late. NPU frequency samples were 1 GHz in all four runs, with sampled NPU temperature ranges 27.8–33.3°C, 32.4–35.2°C, 34.2–36.1°C, and 35.2–36.1°C respectively in test order. Sampling was once per second; this is not a long-duration thermal qualification.

At 70 FPS with two contexts, mean frame ages for successive 10-second blocks were 35.5, 40.2, 241.8, 713.3, 1,067.1 and 1,457.0 ms; maximum waiting frames after dispatch were 3, 4, 25, 70, 93 and 107. Thus the backlog grew rather than merely producing isolated spikes. With three contexts, corresponding mean ages were 27.3, 27.8, 28.7, 28.5, 29.5 and 28.7 ms, with maximum waiting queue at most one. At 65 FPS, mean ages over successive 10-second blocks remained 27–30 ms for both configurations.

The roughly 28–32 ms result-age percentiles are greater than one 65 FPS frame interval (15.38 ms) and one 70 FPS frame interval (14.29 ms). Keeping up in throughput does not imply a result is available before the next frame.

## Artifacts and reproduction

`ordered65-{2,3}.csv`, `ordered70-{2,3}.csv` contain per-frame timings and queue depth; corresponding `.csv.detections.csv` files contain source-coordinate detections, `.producer.csv` contains scheduled and actual publication times, and `.summary.json` contains statistics. `fps-sweep-thermal.csv` is the sampled NPU trace. `analyze_ordered.py PREFIX --fps 65` or `--fps 70` validates ordering, timestamp identity and timing statistics. `fps_sweep.py` launches the four configurations in the recorded sequence; its board dependencies and compilation are documented in `ORDERED_60FPS.md`.

The historical raw CSV files and scripts referenced above are not included in this repository.
