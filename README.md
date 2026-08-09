# UAV Tracking Experiment

Independent experiment workspace for comparing person multi-object trackers on the same input and YOLO detector.

## Migrated assets

- `models/visdrone_person_vehicle_finetune_960.pt`: person/vehicle detector (`0=person`, `1=vehicle`).
- `models/visdrone_person.pt`: person-only detector (`0=person`).
- `models/yolo26n-reid.onnx`: explicit Tracker ReID encoder for appearance association.
- `data/input/test.mp4`: smoke-test video.
- `configs/trackers/`: tracker YAML copies from Ultralytics 8.4.70.
- `docs/`: experiment specification.

The VisDrone2019-VID-test-dev image sequences and annotations are available under
`data/input/VisDrone2019-VID-test-dev/`.

## Current status

Phase 1A currently provides validated experiment configuration, person detection,
one sequential tracking loop, diagnostic video output, and reproducible run data.
All seven configured runtime paths are now individually verified: ByteTrack,
BoT-SORT, BoT-SORT + Tracker ReID, Deep OC-SORT, Deep OC-SORT + Tracker ReID,
TrackTrack, and TrackTrack + Tracker ReID. The verified ReID paths use CUDA ONNX
Runtime and record their actual execution providers in each run summary and log.
Detection Ground Truth matching is implemented for the recorded operating point.
Formal MOT evaluation now uses TrackEval 1.3.0 for HOTA, CLEAR/MOTA/IDSW, and
Identity/IDF1 metrics. A validated, resumable 6-sequence by 7-tracker benchmark
matrix is available for the selected `visdrone_person.pt` detector at image size
960. The active 42-cell matrix is complete. `uav0000268_05773` is excluded from
the current Person acceptance set by user decision because it does not contain
visually valid person targets for the current operating environment; its configs,
data, and historical outputs remain available. TrackTrack + Tracker ReID is the
accuracy candidate (macro HOTA 34.44, micro IDF1 59.28, 113 ID switches), while
TrackTrack is the speed/accuracy candidate (macro HOTA 32.52, micro IDF1 55.82,
134 ID switches, weighted 24.34 FPS). The detector remains the current Phase 1A
bottleneck: its active six-sequence operating point is 32.32% precision, 72.38%
recall, and 44.69% F1, with severe sequence-specific false positives and misses. Formal
results are stored under
`outputs/person/benchmarks/phase1a_visdrone_mot_val_imgsz960/`.

A controlled six-sequence detector A/B check at the same 960 / confidence
0.1 operating point now compares `visdrone_person.pt` with
`train_visdrone_person_mot_960.pt`. The candidate improves micro precision from
32.32% to 49.54% and micro F1 from 44.69% to 56.41%, but lowers micro recall
from 72.38% to 65.49% and small-target recall from 40.04% to 26.14%. It therefore
remains a precision/F1 candidate and does not replace the current detector for
the stated goal of reducing missed people. The table and machine-readable
summary are stored under
`outputs/person/benchmarks/phase1a_detector_ab_imgsz960/`; the detection-only
Ground Truth / baseline / candidate video for `uav0000086_00000_v` is
`outputs/person/comparisons/uav0000086_ground_truth_vs_detectors_img960.mp4`.

A focused `uav0000086_00000_v` recall diagnostic lowered detector inference
confidence from 0.1 to 0.05 without changing the model or image size. For the
current detector, recall increased from 72.48% to 75.58% and small-target recall
from 46.41% to 50.97%, but precision fell from 60.06% to 48.95%. The MOT-trained
candidate showed the same tradeoff: recall 70.54% to 75.44%, small-target recall
40.55% to 48.48%, and precision 55.61% to 45.04%. BoT-SORT produced byte-identical
track CSV output at detector confidence 0.1, detector confidence 0.05, and a
diagnostic second-stage `track_low_thresh=0.05`; HOTA, IDF1, MOTA, and IDSW were
unchanged. The lower-confidence boxes therefore do not improve the current
tracking chain and are not adopted as the formal operating point.

Select the tracker only by its validated YAML while keeping the same experiment
configuration:

```powershell
E:\anaconda3\envs\torchreid\python.exe scripts\run_tracker.py `
  --tracker-config configs\trackers\bytetrack.yaml `
  --experiment-name bytetrack_example
```

Each run requires a new name and writes an independent directory below
`outputs/person/`; existing experiment directories are never overwritten.
Use `--no-save-video` for metric-only batch runs. It retains CSV/JSON outputs
needed by the evaluators, records `save_video: false` in the run summary, and
excludes annotated-video encoding from the reported timing scope.
The diagnostic video draws detector results as thin yellow boxes and confirmed
tracks as thick green boxes with temporary Track IDs. `frame_diagnostics.csv`
records per-frame detection, tracked, and untracked-detection counts so detector
misses can be separated from tracker filtering without claiming identity accuracy.

Two controlled detector diagnostics are available without changing the video,
model, runtime, or Tracker YAML:

- `configs/experiments/detector_conf025_iou070.yaml`
- `configs/experiments/detector_conf025_iou050.yaml`

Select either one with `scripts/run_tracker.py --config ...`; keep the same
`--tracker-config` when comparing detector settings.

Numbered JPG sequences are supported directly and require an explicit
`source_fps` because they do not carry embedded timestamps. Available VisDrone
sequence configurations currently include:

- `configs/experiments/visdrone_uav0000249_00001.yaml`: sparse smoke sequence.
- `configs/experiments/visdrone_uav0000073_04464.yaml`: dense crowd with the historical person/vehicle model.
- `configs/experiments/visdrone_uav0000073_04464_person.yaml`: dense crowd with the person-only model.

Run the dense crowd sequence with:

```powershell
E:\anaconda3\envs\torchreid\python.exe scripts\run_tracker.py `
  --config configs\experiments\visdrone_uav0000073_04464_person.yaml `
  --tracker-config configs\trackers\botsort.yaml `
  --experiment-name visdrone_uav0000073_04464_person_botsort
```

For image sequences, `source_frame_index` in CSV output preserves the numeric
JPG filename so later Ground Truth evaluation can align frames exactly.
VisDrone person Ground Truth loading now preserves categories `1` and `2`, Track
IDs, bounding boxes, truncation, and occlusion while separating ignored regions.
Formal MOT identity metrics require matching VisDrone Ground Truth. The recorded
detection operating-point evaluation is described below.

New experiment runs record raw yellow-box output in `detections.csv`. Evaluate
one run at the project person protocol (`VisDrone categories 1+2`) and IoU 0.5:

```powershell
E:\anaconda3\envs\torchreid\python.exe scripts\evaluate_detections.py `
  --detections outputs\person\EXPERIMENT\detections.csv `
  --ground-truth data\input\VisDrone2019-VID-test-dev\annotations\uav0000073_04464_v.txt `
  --expected-frame-count 312 `
  --minimum-confidence 0.1
```

Predictions covered at least 50% by VisDrone ignored regions are excluded before
one-to-one matching. The resulting Precision/Recall/F1 describe only the recorded
detector operating point; they are not AP or MOT identity metrics. The evaluation
also reports GT recall grouped by the original annotation's occlusion and truncation
values. Its bbox-height groups (`<=30`, `>30 to 60`, and `>60` pixels) are an explicit
project diagnostic convention, not an official VisDrone metric. Per-group precision
is intentionally not reported because unmatched predictions have no GT attribute.
`--minimum-confidence` can only filter detections already present in the CSV. It
cannot evaluate a threshold below the inference confidence used to create that CSV.

Evaluate the corresponding temporary person tracks with TrackEval metrics:

```powershell
E:\anaconda3\envs\torchreid\python.exe scripts\evaluate_tracks.py `
  --tracks outputs\person\EXPERIMENT\tracks.csv `
  --ground-truth "data\input\VisDrone2019-MOT-val (1)\VisDrone2019-MOT-val\annotations\SEQUENCE_v.txt" `
  --expected-frame-count FRAME_COUNT
```

## Phase 1A benchmark matrix

The fixed active comparison manifest is
`configs/benchmarks/phase1a_visdrone_mot_val_imgsz960.yaml`. It validates all
sequence, Ground Truth, detector, and tracker paths before starting work. Preview
the complete 42-cell plan without writing outputs:

```powershell
E:\anaconda3\envs\torchreid\python.exe scripts\run_benchmark.py --dry-run
```

Run or resume one new matrix cell and automatically create both evaluations:

```powershell
E:\anaconda3\envs\torchreid\python.exe scripts\run_benchmark.py --max-runs 1
```

The default is deliberately one new tracking run per invocation. Completed cells
are skipped, missing evaluations are resumed, and partially recorded tracking
directories stop the batch instead of being overwritten. Metric-only runs never
encode video. Partial and final JSON/CSV reports are updated below
`outputs/person/benchmarks/phase1a_visdrone_mot_val_imgsz960/`.

Recommended Python executable:

```text
E:\anaconda3\envs\torchreid\python.exe
```

Do not import code from the legacy `E:\ByteTrack\yolox` or `drone_ai` packages.
