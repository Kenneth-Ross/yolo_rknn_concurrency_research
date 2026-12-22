# Ordered 60 FPS replay: two and three RKNN contexts

## Setup

One producer publishes a single ordered stream at 60 FPS for 60 seconds (3,600 frames). A no-drop shared-memory queue feeds two or three worker threads in one consumer process. Each worker owns an independent RKNN context, pinned to a different RK3588 NPU core, and uses preallocated input/output memory. Workers perform NMS-free one-to-one inference, CPU top-k, confidence filtering, box validation and coordinate mapping. A coordinator writes detections in input order, so a later completed inference can wait for earlier results. Each worker performs 20 warmup inferences before the producer starts.

The tested `one2one-hybrid.rknn` uses UINT8 RGB input and hybrid INT8/FP16 internals. The input consists of 120 predecoded, letterboxed 640×640 frames repeatedly replayed; those frames show almost the same scene. No camera, network or video decode was involved. Publication time is the timestamp taken when the producer places a frame reference in the queue. Result time is recorded after writing detections to a buffered C++ file stream; it does not include flushing to storage or delivery to a downstream subscriber. Thus result age is not camera-exposure-to-consumer latency.

## Results

| Metric | Two contexts | Three contexts |
|---|---:|---:|
| Published / ordered results | 3,600 / 3,600 | 3,600 / 3,600 |
| Actual publication rate | 60.00 FPS | 60.00 FPS |
| Ordered completion throughput, first publication to last result | 59.99 FPS | 59.99 FPS |
| Mean result age | 29.04 ms | 27.76 ms |
| Median result age | 29.81 ms | 27.35 ms |
| p95 result age | 31.46 ms | 31.39 ms |
| p99 result age | 31.66 ms | 31.79 ms |
| Maximum result age | 107.22 ms | 47.46 ms |
| Mean worker input + inference + top-k | 28.68 ms | 27.57 ms |
| p95 worker latency | 31.20 ms | 31.17 ms |
| Maximum frames outstanding at a publication, including in-flight and completed-but-not-emitted | 7 | 3 |
| Maximum frames waiting at worker dispatch, excluding the dispatched frame | 0 | 0 |
| Outstanding at last publication | 2 | 2 |
| Time from final publication to final ordered result | 31.25 ms | 30.47 ms |
| Producer publications more than one frame period late | 0 | 0 |

All 59 complete one-second windows measured while the producer was active had 60 ordered results per second except the first, which had 59 while the pipeline filled. For two contexts, eight frames exceeded 33.33 ms age and six exceeded 50 ms. The largest age was associated with 79.62 ms between worker completion and ordered buffered output; its inference/worker latency was 27.45 ms. The precise cause of that delay was not established. For three contexts, three frames exceeded 33.33 ms and none exceeded 50 ms. All 3,600 frames in both runs exceeded the 16.67 ms frame interval in age.

Both outputs contained 48,360 detection rows, and their detections were identical to each other and to the single-context output for the repeated 120 frames. Sequence numbers were checked for gaps and order; timestamps were checked against the producer log. This is inference parity on replayed frames, not labeled accuracy or out-of-distribution validation.

Queue-depth definitions matter: `queue_at_dispatch` is the number of already-published frames still waiting to be assigned immediately after a worker claims its frame. `max_waiting_at_publication` in the JSON includes the just-published frame, so a maximum of one is consistent with no extra frame waiting at dispatch. Outstanding includes processing and results waiting for ordered emission; it is not the same as the NPU waiting queue.

The runs show that both configurations kept pace with this particular 60 FPS replay for one minute without intentional drops. They do not establish performance with a physical camera, image decode, interprocess pixel transport, result network delivery, other workloads, or long-duration thermal behavior. The three-context run followed the two-context run; each configuration was measured once. The tail differences and maximums therefore should not be treated as statistically established advantages.

## Reproduce

On the board, use `ordered_consumer.cpp`, `ordered_producer.py`, `detection_utils.hpp`, the pinned model and `stream.rgb`. Compile with the board RKNN headers and libraries:

```sh
g++ -O3 -std=c++17 -pthread ordered_consumer.cpp \
  -I$RKNN_ROOT/include \
  -lrknnrt -lcrypto -o ordered_consumer
export LD_LIBRARY_PATH=$RKNN_ROOT/aarch64
python3 ordered_producer.py 2 ordered60-2 --seconds 60
python3 ordered_producer.py 3 ordered60-3 --seconds 60
```

`analyze_ordered.py PREFIX` validates and summarizes the producer and consumer CSVs. Its JSON includes one-second completion rates, queue and age statistics. The local artifacts are `ordered60-{2,3}.csv`, `.producer.csv`, `.csv.detections.csv`, and `.summary.json`. Percentiles use nearest-rank-like indexing over all 3,600 timed frames; warmups are excluded before publication.

The historical raw CSV files and scripts referenced above are not included in this repository.
