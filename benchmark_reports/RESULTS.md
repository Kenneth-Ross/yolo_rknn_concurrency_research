# Completed YOLO26n-P2 evaluation

## Models and correctness

The P2 `p2-best.pt` is the completed 200-epoch checkpoint copied after training completed. Its SHA-256 is `2d2fe5e2c2dbfae84016f753b0d337fc557883b850ce64a9c8f20efdee5a8004`. The stock comparison is the completed four-class stock YOLO26n checkpoint used in the earlier evaluation.

The model is the **one-to-one, NMS-free** head. The earlier flattened P2 output caused RKNN register-width errors and corruption. This export exposes eight spatial tensors (four box and four class heads) and performs decoding and native two-stage top-k on CPU. The compiled hybrid model `p2-hybrid.rknn` (SHA-256 `c92fa254bd10f4643f6a1adc579055a922ae10798dd80fb102295985686005fe`) accepts uint8 RGB, uses hybrid INT8/FP16 and keeps regression and output heads in FP16. Toolkit 2.3.2 built the model and the recorded build log has no earlier register-width errors.

On 20 varied FSOCO images, 337/337 PyTorch detections matched exported ONNX by class and IoU≥0.5, mean matched IoU 0.999995. On the first input, standard and preallocated RKNN I/O produced bit-identical eight-head raw tensors with no non-finite values. Two- and three-context smoke-test detections were identical, and the complete 60 FPS two- and three-context runs produced identical detection CSVs. These checks do not prove parity for every input. On 535 labeled images, 7,249/7,566 ONNX detections had same-class RKNN matches at IoU≥0.5 and confidence 0.25 (95.81%); this is agreement, not ground-truth recall.

## Labeled FSOCO-derived test

Both models were evaluated with the same one-to-one top-k, 640×640 letterboxing and confidence 0.001 for AP, with the same Ultralytics IoU/AP implementation. The main subset contains 535 images after removing exact training/validation overlaps and duplicate test images. This is not a track-independent split. There are 8,507 scored cone labels plus 640 `unknown_cone` labels; the strict metric excludes unknown targets and can count predictions on them as false positives. See `../EVALUATION.md` for source, filtering and caveats.

| Metric | Stock ONNX | Stock RKNN | P2 ONNX | P2 RKNN |
|---|---:|---:|---:|---:|
| mAP50 | 83.37% | 82.22% | 86.25% | 84.37% |
| mAP50–95 | 58.10% | 56.10% | 59.88% | 57.93% |
| Blue AP50 | 84.85% | 83.78% | 87.98% | 86.58% |
| Large-orange AP50 | 86.47% | 84.72% | 86.44% | 84.73% |
| Orange AP50 | 78.66% | 77.69% | 83.04% | 80.41% |
| Yellow AP50 | 83.50% | 82.70% | 87.55% | 85.76% |

P2 gains 2.15 percentage points mAP50 over stock on RKNN. P2 RKNN is 1.88 points below P2 ONNX, exceeding the proposed ≤1-point difference; this compares different host/runtime implementations and is not solely attributable to quantization without further isolation.

At confidence 0.25 and IoU 0.5, recall for 7,913 small boxes (<32×32 pixels at model-input scale) was **76.56% stock RKNN vs 79.69% P2 RKNN**. This is recall by box size, not physical distance or AP. The P2 single-context standard-I/O batch processed all 689 source test images with six invalid or fully clipped above-0.001-threshold candidates; the first 20 were excluded from the timing statistics.

On the secondary 621-image two-class workspace subset excluding identifiers found in training/validation, blue/yellow-only strict mAP50 was 74.91% stock RKNN and 77.70% P2 RKNN; mAP50–95 was 40.21% and 40.90%. This dataset can share adjacent scenes with training and does not evaluate orange classes.

## Orange Pi performance

Single core, 689 FSOCO images, standard RKNN I/O, confidence 0.001, including pre-processing and buffered CSV output; 669 timed images after the first 20:

| Stage | Mean | p95 |
|---|---:|---:|
| Image decode | 7.12 ms | 8.16 ms |
| Resize, letterbox, RGB | 2.94 ms | 3.08 ms |
| RKNN input | 0.18 ms | 0.21 ms |
| RKNN run | 44.15 ms | 45.84 ms |
| Retrieve eight outputs | 1.33 ms | 1.33 ms |
| Decode, top-k, buffered CSV | 3.16 ms | 3.24 ms |
| **Total** | **58.89 ms** | **61.21 ms** |

The benchmark uses file images, not a live camera. For the ordered replay below, input frames were predecoded, 640×640 RGB, shared by reference, and repeated. It excludes capture, decode, network and downstream delivery. Result age includes CPU box decode/top-k and writing detections to a buffered stream, not file flush. Each context uses preallocated I/O and one NPU core, with 20 warmups before producer start. No-drop tests retain all frames and emit detections in order.

| Input | Contexts | Frames | Completion FPS | Mean age | p95 age | p99 age | Peak waiting after dispatch | Outstanding at end | Drain |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 30 FPS, 20 s | 2 | 600 / 600 | 29.96 | 54.03 ms | 62.51 ms | 63.08 ms | 0 | 2 | 0.059 s |
| 60 FPS, 60 s | 2 | 3,600 / 3,600 | 34.42 | 22.60 s | 42.83 s | 44.25 s | 1,546 | 1,549 | 44.59 s |
| 60 FPS, 60 s | 3 | 3,600 / 3,600 | 52.63 | 3.95 s | 7.85 s | 8.29 s | 425 | 429 | 8.42 s |

In the 60 FPS tests, P2's mean RKNN run / CPU postprocess times were 48.10 / 9.71 ms with two contexts and 48.46 / 8.22 ms with three contexts, under concurrency. The stock model sustained the same replay at 60 FPS with two and three contexts in separate earlier runs, with approximately 29.04 and 27.76 ms mean age. The P2 and stock tests were sequential, not randomized and not a real-camera throughput comparison. Each P2 configuration was run once, except for the repeated clean 30 FPS run. Continuous thermal behavior was not recorded.

The results support testing P2 at 30 FPS but do not support a no-drop 60 FPS deployment on the tested pipeline. The spatial-head postprocessing cost and eight output transfers deserve further profiling before concluding that the NPU is the only bottleneck.

## Files and reproduction

- `export.py`, `build.py`, `p2-hybrid.quantization.cfg`: one-to-one ONNX export and hybrid conversion. A rebuilt model must be independently validated and its hash explicitly updated in the runners.
- `p2_post.hpp`, `infer.cpp`: spatial-head CPU decode and labeled-image inference. `ordered.cpp`, `producer.py`: ordered no-drop stream test.
- `fsoco-onnx-metrics.json`, `fsoco-rknn-metrics.json`, `fsoco-onnx-size.json`, `fsoco-rknn-size.json`: primary labeled results. `utsma-onnx-metrics.json`, `utsma-rknn-metrics.json`: secondary two-class results.
- `p2-30-2-clean.csv`, `p2-60-{2,3}.csv`, corresponding producer and detection CSVs, and summary JSON files: per-frame stream evidence. `p2-fsoco-timings.csv` is the image stage timing.

The board executable `infer` takes `model image-directory output-prefix`; compile with RKNN headers, `-lrknnrt -lcrypto` and `pkg-config --cflags --libs opencv4`. `ordered.cpp` uses `-pthread` and the same libraries. `producer.py` is run from the board benchmark directory, e.g. `python3 p2-eval/producer.py 3 p2-60-3 --seconds 60`. RKNN runtime 2.3.2 and driver 0.9.7 were used. Input data and calibration paths currently depend on the local workspace.

The historical raw CSV files and scripts referenced above are not included in this repository.
