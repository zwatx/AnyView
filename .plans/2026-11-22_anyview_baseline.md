# AnyView autonomous tracking baseline

The existing build drew six tracks at San Diego and assigned team numbers to every projected point. Against Team 2102’s visible main-camera annotations, every spatially matched point carried the opposite alliance. An RGB input experiment fixed the alliance colors on this footage and found substantially more robots. It still assigned five of the six robots to the wrong team when matched. The five identity errors were consistent team-number permutations across the sampled auto, which puts lineup confirmation ahead of more work on tracking through crossings.

## Independently labeled replay

2026 San Diego qualification 14. At 10 Hz, 990 visible robot samples in the 20-second autonomous window passed the annotation filters, equivalent to 99.0 visible robot-seconds. Position matches use a 1 m radius and one-to-one assignment by distance. Each robot can contribute up to 200 samples. [Match and video](https://www.thebluealliance.com/match/2026casnd_qm14) · [Team 2102 reference labels at the evaluated revision](https://github.com/Paradox2102/frc-vision-scorer/tree/9f2f9e97d698e4391d5818d0a852c2e3691dbe27/data/eval/ground_truth/2026casnd_qm14)

| Run | Correct team | Wrong team on correct alliance | Wrong alliance | No track matched within 1 m |
| --- | ---: | ---: | ---: | ---: |
| Current AnyView | 0 | 0 | 579 | 411 |
| Reference start time | 0 | 0 | 715 | 275 |
| Reference start time and RGB input | 134 | 781 | 0 | 75 |

- **Match timing.** The current detector started at frame 630 (10.511 s). The reference marks frame 450 (7.508 s). The unmodified run omits 30 inference samples from the start of auto. The second and third runs used frame 450 through a benchmark-only override.
- **Robot color.** The current adapter sends OpenCV BGR frames into the ONNX preprocessing path. Converting those frames to RGB before the existing preprocessing changed spatial coverage from 715/990 to 915/990 (72% to 92%) with the same reference start and calibration. The direction of the result held at 0.75 m and 1.5 m. Median and 90th-percentile position error among the 915 RGB matches were 0.36 m and 0.72 m. These errors describe the points that matched within the gate.
- **Opening lineup.** In the RGB trial, every matched point for 10625 showed 2839, every matched point for 2839 showed 3128, and every matched point for 3128 showed 10625. Blue teams 8891 and 9615 were consistently swapped. All 134 matched points for 2984 were correct. Only one review cluster remained flagged across the available clip. A bad opening assignment can persist without producing a crossing alert.

The download stopped before the end of the match. The recovered 55-second, 1920×1080, 59.94 fps prefix covers all of auto. I checked label positions against the source at four frames from the start and through early teleop. The prefix differs from the exact annotated file by container and length. Scoring uses the nearest keyframe within two frames, accepting only points marked visible in the main camera. The scorer pairs spatially before looking at team or alliance. It measures identity and coverage against visible labeled points. It does not estimate false-positive precision elsewhere on the field.

I fit a single benchmark homography to Team 2102’s main-camera pixel and metric coordinates after auto (frames 1800–3199), then scored the earlier auto window. Thus the identity labels and auto trajectory samples are independent of the fit, while the calibration still depends on reference data from the same camera. Reported position error is conditional on that calibration. This is one broadcast and one phase. Review time and the effect of applying manual corrections were outside these runs.

## Local replay

2026 Dripping Springs qualification 1 ran on the Mac with the bundled ONNX model and the saved calibration. It completed in **80.75 seconds**, processed **1,630 video samples** from the detected 5.506 s start, and built six tracks. It produced **934 projected auto points out of 1,200 possible slot samples** and flagged **24 review clusters** across the match. Only eight auto points were attributed to 4639. This match has no independent team-by-frame labels, so these counts measure output and review volume. [Local score JSON](../work/benchmark/local/score.json)

Both replays used 10 Hz maximum sampling, a 960 px inference width cap, 0.50 confidence, and 0.55 IoU. Those settings match the saved local job. The local score uses its unverified saved calibration. San Diego uses the main-camera crop and calibration in the benchmark seed.

## Baseline and compatibility checks

- Preserved the pre-milestone HEAD, tracked diff, untracked source archive, and SQLite snapshot under [work/baseline](../work/baseline). The source video and tracked model stayed in their original paths. Benchmark writes went to separate directories.
- Fixed the four watcher tests that depended on an initialized default database. A clean temporary copy with an empty data directory passed **154 backend tests**, Ruff, Python compilation, and the Python dependency check. Fresh frontend install, lint, and build passed.
- The CI dependency audit failed on the existing frontend lockfile with seven high and four moderate findings. The benchmark used that lockfile to preserve the baseline.
- From the copied saved job, the API still served MP4 byte ranges, 8,956 projected points, 46 manual identity evidence records, and 16 resolved clusters. The new Dripping Springs run served its source and review crops, and exposed the match-relative timeline with an offset within 1 ms of the detected start. The UI itself was not exercised in a browser.

[Benchmark runner](../work/benchmark/run_match.py) · [Scorer](../work/benchmark/score_match.py) · [San Diego calibration seed](../work/benchmark/2102/seed.json) · [Current run](../work/benchmark/2102/run/score.json) · [Reference start](../work/benchmark/2102/aligned/score.json) · [RGB trial](../work/benchmark/2102/rgb/score.json)

## Next implementation decision

Validate RGB preprocessing on another event and make the opening team assignments confirmable before an auto path counts as reviewed. The San Diego run shows why a crossing-only review queue misses the largest identity problem in this sample. Also address the three-second clock discrepancy so the review can start at the first movement. Reuse the same labeled clip to measure improvements and reserve a different event for the first held-out check.

## Second slice results

The bundled ONNX adapter now converts OpenCV's BGR frames to RGB before inference. On Curie QM8, with the same reference start and calibration in both runs, the legacy input matched 347 of 959 visible reference samples at 1 m, including 346 on the wrong alliance. RGB matched 532, including four on the wrong alliance. Team 2102 supplies five labeled robots for this match. I verified the video and annotations at four frames and used its early teleop annotations for the camera fit. [Curie QM8](https://www.thebluealliance.com/match/2026cur_qm8) · [Curie labels](https://github.com/Paradox2102/frc-vision-scorer/tree/9f2f9e97d698e4391d5818d0a852c2e3691dbe27/data/eval/ground_truth/2026cur_qm8) · [BGR result](../work/benchmark/curie/bgr/score.json) · [RGB result](../work/benchmark/curie/rgb/score.json)

The production retrack endpoint processed the San Diego source from 7.5075 s, then the lineup endpoint saved a six-track correction derived from the reference assignments. The API continued to serve the previous source and then returned the newly completed tracks for the match. Of the 990 visible auto samples, **915 matched the correct team and 75 had no nearby track**. In the RGB baseline with the same start, 134 matched the correct team. This exercises the correction path with known answers. It does not measure how quickly a scout can identify the bumpers. Both independent-event measurements are limited to auto. [Corrected San Diego result](../work/benchmark/2102/production-retrack/score.json)

Team 2102 publishes its trained field and bumper detectors, digit reader, and robot embedder through Git LFS. I downloaded the digit-reader checkpoint and verified its SHA-256 against the published pointer. The public Curie and San Diego annotations were used for evaluation. The benchmarks ran AnyView's bundled detector. Evaluating the published weights would be a separate comparison. [Published weights and model list](https://github.com/Paradox2102/frc-vision-scorer#model-weights)

## Published model comparison

I downloaded the 2102 field and bumper checkpoints at revision `9f2f9e9`, verified their LFS hashes, and exported both to 640 px ONNX. I ran them alongside AnyView's bundled detector on the same main-camera clips. At the detector stage, samples were taken at 5 Hz, with a 0.50 confidence cutoff and a 1 m spatial association radius. Curie has labels for five robots. Unmatched boxes can include unlabeled robots or ambiguous locations. [Team 2102 model list](https://github.com/Paradox2102/frc-vision-scorer#model-weights) · [San Diego detector and OCR results](../work/benchmark/2102/model-comparison.json) · [Curie detector and OCR results](../work/benchmark/curie/model-comparison.json)

| Visible sample matched before tracking | San Diego QM14 | Curie QM8 |
| --- | ---: | ---: |
| AnyView full-robot detector | 403/494 | 258/479 |
| 2102 field detector | 414/494 | 222/479 |
| 2102 bumper detector | 440/494 | 281/479 |

The field checkpoint has one robot class and no alliance labels. The bumper checkpoint emits red and blue classes. At 10 Hz and with the same reference start and calibration, tracking with the bumper model matched **901/990** visible robot samples at San Diego compared with **915/990** for AnyView, and **619/959** at Curie compared with **532/959**. Curie matched-position median error fell from 0.68 m to 0.40 m. Correct team naming before review stayed low for both detectors. These two broadcasts do not establish performance on other camera angles or footage excluded from model training. [San Diego bumper tracking](../work/benchmark/2102/bumper-track/score.json) · [Curie bumper tracking](../work/benchmark/curie/bumper-track/score.json)

The published digit reader, supplied with each match roster, was correct on all **219 accepted reads** out of **244** matched bumper crops and declined to name the other 25. The unrestricted greedy digit string was exact in 117 of the 244 crops. This sample only measures scoring when a bumper was already detected and spatially matched. Adjacent samples can contain the same robot and similar views. The digit reader was tested separately from app lineup assignment.

The Team 2102 bumper detector is available as an opt-in for recorded jobs and replay reruns. AnyView remains the default. The exported bumper model is installed locally in the ignored data directory. Its ONNX SHA-256 is `ebd4528bb88d9a7a34f4da8411a56ca46e086a547a430b0486b8367e1ef03d5a`. A real-video API rerun selected that file, completed with six tracks, and left both the old and new source replays accessible. [Export script](../work/benchmark/2102/export_detectors.py) · [Comparison runner](../work/benchmark/2102/compare_models.py) · [Replay smoke log](../work/benchmark/2102/bumper-api.log)

## Opening lineup with the digit reader

I ran both clips through the recorded-job API with the Team 2102 bumper detector, the published digit reader exported to ONNX, and the same reference-aligned starts and calibrations as the detector comparison. I checked each suggested team against its position in the labeled footage and confirmed the accepted suggestions through the lineup API. The denominator is visible labeled robot samples at 10 Hz in auto. A correct sample has a track within 1 m and the correct team number.

| Match | Verified lineup suggestions | Before confirmation | After confirmation |
| --- | ---: | ---: | ---: |
| San Diego QM14 | 5 | 169/990 (17.1%) | 801/990 (80.9%) |
| Curie QM8 | 2 | 167/959 (17.4%) | 450/959 (46.9%) |

The matched track counts stayed at 901 and 619 respectively. The improvement came from team assignment on existing tracks. Curie has reference labels for five robots. Both clips come from Team 2102's public benchmark and cover auto only. [San Diego job results](../work/benchmark/2102/ocr-e2e-verified/ocr-results.json) · [Curie job results](../work/benchmark/curie/ocr-e2e-verified/ocr-results.json)

The ONNX output agreed with the upstream PyTorch scorer on 18 crop and roster pairs, with a maximum absolute log-score difference of 0.0000725. The exported ONNX SHA-256 is `027f46a3f214d2e5c20a8844f12bf24e6846c35d0763d0f9679dab53c6b223be`. In the browser, I checked that selecting a read sought to its source timestamp and that **Use bumper reads** left five choices pending with the remaining track blank. After **Confirm lineup** the five persisted through reload. [ONNX export](../scripts/export_team2102_digits.py)

## Full-match segment reads

The recorded-job API processed all 163 seconds of Dripping Springs QM1, with an automatically detected start at source time 5.5055 s. The final job sampled 1,630 frames, produced the same 5,777 projected points as the baseline, and added 48 bumper evidence rows. The latest supporting read was at 155.9 s into the match. Wall time was 70.83 s through the queue, compared with 61.41 s for a direct baseline worker run. [Official roster](https://frc-events.firstinspires.org/2026/TXDRI/qualifications/1) · [Completed job metadata](../work/benchmark/full-match/local-final/run.json)

The comparison holds detections, tracks, and the confirmed opening selections fixed. Dripping Springs is scored against the earlier replay's manually pinned segments, with exact frame alignment and a 0.9 m position gate. The other matches are scored against Team 2102's visible main-camera hand labels within 1 m. Full public video downloads returned partial files, so the scored public teleop windows cover only 23–45 s at San Diego and 23–32 s at Curie.

| Match | Correct auto samples before → after | Correct teleop samples before → after |
| --- | ---: | ---: |
| Dripping Springs QM1 | 82 → 82 / 93 | 164 → 1,135 / 2,830 |
| San Diego QM14 | 801 → 901 / 990 | 740 → 1,070 / 1,180 |
| Curie QM8 | 450 → 575 / 959 | 179 → 257 / 417 |

Of the scored Dripping Springs teleop samples, 884 still lack a nearby track and 811 have the wrong team. The number of unresolved review clusters there moved from 31 to 33 after opening confirmation. The pass uses agreeing reads from at least two frames and keeps opening reads as suggestions. A saved manual assignment takes precedence over bumper evidence. [Before-and-after counts](../work/benchmark/full-match/comparison-all.json) · [Scoring script](../work/benchmark/full-match/compare_recorded.py)

## Detection misses and track coverage

I compared detections before association with the tracked positions within the same field-distance gates. On the two public excerpts, 587 of the 675 baseline misses had no projected detector candidate associated to the label within 1 m. On Dripping Springs teleop, 403 of 884 misses had no nearby candidate at 0.9 m. The rest had a nearby candidate, but no nearby track. These are one-to-one matches, so a candidate already associated with a neighboring label cannot explain a second robot.

The calibrated bumper pipeline now removes duplicate same-alliance boxes before association. When the wide view is short of three moderate-confidence projected detections on either alliance, it checks two overlapping field views using the same working-resolution cap. It adds non-overlapping candidates and retains existing wide-view observations when the boxes agree. Promoting a weak overlapping wide-view observation using a close-up score reduced San Diego's early-teleop coverage in a measured trial. A global assignment solver, alternate tracker, and narrower recovery gates also showed no consistent gain across the three inputs. [Cached detections and tracker comparison runner](../work/benchmark/tracking/compare_tracking.py) · [Merge variants](../work/benchmark/tracking/sweep_merge.py)

| Match | Auto samples without a nearby track | Teleop samples without a nearby track |
| --- | ---: | ---: |
| Dripping Springs QM1 | 11 → 6 of 93 | 884 → 466 of 2,830 |
| San Diego QM14 | 89 → 73 of 990 | 108 → 93 of 1,180 |
| Curie QM8 | 340 → 291 of 959 | 138 → 126 of 417 |

The full Dripping Springs rerun processed all 1,630 sampled frames through the queued job API. The close-up pass ran on 1,563 frames, contributed 621 candidate boxes, and the pre-tracker pass removed 128 duplicate wide-view boxes. Wall time was 210 s compared with 71 s in the earlier baseline API run. Other benchmark jobs shared this Mac during part of the rerun, so the wall times describe the observed runs. After opening confirmation, Dripping Springs correctly named 1,547 of the scored teleop samples, up from 1,135. Incorrect team assignments rose from 811 to 817 and unresolved review clusters fell from 33 to 21. The reference uses the older replay's manually reviewed intervals. The two public teleop scores cover the same short windows as in the previous benchmark. [Full job metadata](../work/benchmark/tracking/local-verified/run.json) · [Scored before-and-after results](../work/benchmark/tracking/verified-comparison-all.json)

### Data for a detector fine-tune

The remaining public misses include bumpers behind the hub, robots partly hidden by fuel or transparent rails, and visually overlapping robots. Visible bumper faces in those cases are useful detector labels. Fully hidden robots belong in a tracking evaluation of occlusion and recovery. [Miss examples](../work/benchmark/tracking/remaining-misses.jpg)

Waco already has 717 local frames across 48 match videos. The pilot shortlist contains 36 labeling candidates and 12 separate validation clips. Review boxes as tight visible bumpers using the checkpoint's blue-0, red-1 class order. The 525 older Belton RF-DETR autolabels use robot-wide boxes and share one directory for train, validation, and test. To evaluate a bumper fine-tune, keep Dripping Springs, San Diego, and Curie out of training and use a separate full-match camera when possible. Verify that recall rises at a fixed precision and that end-to-end track coverage rises without more late robot swaps. [Waco labeling shortlist](../work/benchmark/tracking/bumper-labeling-pilot.json)

PyTorch MPS is available on this M3 Max Mac with 48 GB of unified memory, so it can run the first local fine-tuning experiment after the labels are reviewed. Colab is an option for a longer CUDA run once the smaller experiment is ready to repeat. [Colab hardware availability](https://research.google.com/colaboratory/faq.html#resource-limits)

## Waco fine-tuning pilot

I visually reviewed the 48 shortlisted Waco frames and used 33 training frames with 91 boxes and nine validation frames with 20 boxes. Every training and validation frame comes from a distinct video. I accepted 100 proposed boxes and drew 11 boxes manually. I excluded six frames with people on the field and cropped the remaining frames to the main camera to remove the broadcast insets. The source captures are 640 × 360, so some small or partially hidden bumpers remained ambiguous. [YOLO dataset](../work/benchmark/finetune/waco/data.yaml) · [Annotation provenance](../work/benchmark/finetune/waco/annotations.json)

I fine-tuned the pinned Team 2102 bumper checkpoint for eight epochs on the Mac's MPS GPU, freezing the first 10 layers and using AdamW at a starting learning rate of 0.00015. The run took 30 seconds and evaluation used the fixed final epoch. ONNX passed graph validation and ran through AnyView's bumper adapter. [Training results](../work/benchmark/finetune/runs/waco-mps-conservative/results.csv) · [Candidate ONNX](../work/benchmark/finetune/waco-finetuned.onnx)

On the small Waco validation set, mAP at 0.50 IoU rose from 83.5% to 86.9%, while mAP across IoU 0.50–0.95 fell from 60.7% to 58.4%. At 0.35 confidence the candidate matched 18 of the 20 boxes, up from 12, and produced 14 unmatched boxes. Visual inspection found possible missing labels, apparent field-element detections, and ambiguous cases. Both models were scored against the original frozen review. [Validation metrics](../work/benchmark/finetune/comparison.json) · [Unmatched box review](../work/benchmark/finetune/unmatched-review.md)

Before tracking, I sampled the existing benchmark videos at 2 Hz and measured nearby projected detections at 0.35 confidence. The distance gate was 0.9 m at Dripping Springs and 1 m on the public clips. Each sample was paired at most once. These labels cover visible or previously reviewed positions, so the comparison measures coverage for those samples.

| Match | Nearby detector boxes, original → Waco fine-tune |
| --- | ---: |
| Dripping Springs QM1 | 461 → 531 / 579 |
| San Diego QM14 | 383 → 401 / 434 |
| Curie QM8 | 177 → 191 / 275 |

In the full Dripping Springs job with the same tracker and recovery enabled, the candidate regressed. Scored teleop misses increased from 466 to 658 and correctly named samples fell from 1,547 to 1,182, out of 2,830 reviewed samples after opening confirmation. The job processed all 1,630 samples. It removed 607 duplicate wide-view boxes versus 128 with the original model and ran the close-up pass on fewer frames, 1,348 versus 1,563. The checkpoint is saved as an experiment. The next labeling batch should use higher-resolution frames and include difficult visible bumpers alongside ramps, reflections, and other likely false detections. [Cross-event detector comparison](../work/benchmark/finetune/cross-event-comparison.json) · [Full-match comparison](../work/benchmark/finetune/match-comparison-local.json)

## Native HD fine-tuning pilot

I recovered decodable prefixes from ten native 1080p Waco videos and three native 720p-class Belton videos. I reviewed 52 source frames and retained 49 main-camera crops with 126 bumper boxes. The derived dataset uses 30 source frames from eight videos for training and 19 frames from five separate videos for validation. It adds 26 training tiles and 12 reviewed empty crops of ramps, AprilTags, rails, reflections, and station lights. The images retain the source pixels within their crops. [Dataset](../work/benchmark/finetune-hd/dataset/data.yaml) · [Labels and source timestamps](../work/benchmark/finetune-hd/dataset/annotations.json) · [Background crop review](../work/benchmark/finetune-hd/background-review.jpg) · [Official Waco event](https://frc-events.firstinspires.org/2026/TXWAC)

Starting again from the pinned Team 2102 checkpoint, I trained for eight epochs on MPS with the first 19 layers frozen and a 0.00007 starting learning rate. Training took about 40 seconds. I compared the fixed final epoch, the original detector, and the previous Waco pilot in the app's ONNX adapter. [Training results](../work/benchmark/finetune-hd/runs/hd-mps/results.csv) · [HD ONNX](../work/benchmark/finetune-hd/hd-finetuned.onnx)

| Detector | HD validation mAP at 0.50 IoU | HD matched boxes at 0.35 confidence | Unmatched boxes at 0.35 confidence | Nearby detector boxes across reference videos at 0.35 confidence |
| --- | ---: | ---: | ---: | ---: |
| Original Team 2102 | 60.7% | 25/47 | 1 | 1,021/1,288 |
| 360p Waco pilot | 78.9% | 34/47 | 10 | 1,123/1,288 |
| HD pilot | 76.5% | 33/47 | 9 | 1,124/1,288 |

The nearby-box counts reuse the previous 2 Hz comparison on Dripping Springs, San Diego, and Curie before tracking. All three models abstained on the three reserved background crops at 0.35 confidence. The reviewed box set is small and partially obscured bumpers can remain ambiguous. [HD validation metrics](../work/benchmark/finetune-hd/comparison.json) · [Cross-event comparison](../work/benchmark/finetune-hd/cross-event-comparison.json)

The HD checkpoint completed all 1,630 samples in the full queued Dripping Springs job. Scoring used the same reviewed intervals and the same calibrated tracker settings, after saving each run's opening suggestions.

| Detector | Scored teleop samples without a nearby track | Scored teleop samples with the correct team |
| --- | ---: | ---: |
| Original Team 2102 | 466 / 2,830 | 1,547 / 2,830 |
| 360p Waco pilot | 658 / 2,830 | 1,182 / 2,830 |
| HD pilot | 664 / 2,830 | 1,263 / 2,830 |

The HD run removed 715 duplicate wide-view boxes and added 228 close-up candidates. The original run removed 128 duplicates and added 621 candidates. Those counts point to candidate selection and association as the next pieces to measure when a detector gains raw recall. The HD checkpoint is saved separately for experimentation. [Full job metadata](../work/benchmark/finetune-hd/local-hd/run.json) · [Full replay scores](../work/benchmark/finetune-hd/match-comparison-local.json)

## Bumper duplicates after the HD fine-tune

The calibrated wide-view pass now treats same-alliance boxes as duplicates when their intersection covers at least 80% of the smaller box. This catches tight boxes nested inside wider ones even at low intersection over union. Detections are considered in descending confidence as before. A bad wide-view box that contains a small real bumper remains a possible source of false merges.

I replayed cached ONNX candidates with both checkpoints and the same tracker settings. Loosening the cap on close-up candidates reduced HD coverage on the San Diego excerpt. A broader variant that applied containment to close-ups and widened the short-axis proximity check improved coverage on Dripping Springs for both checkpoints, but the full rerun with the original checkpoint increased wrong team assignments from 817 to 1,222. The wide-view containment alone recovered the same 285 HD positions in the cached replay. The close-up rules and calibrated proximity threshold therefore retain their prior behavior. [Discarded broad variant, full-match results](../work/benchmark/duplicate-handling/containment-and-proximity-full-comparison.json)

| Replay | Nearby teleop tracks with the original checkpoint | Nearby teleop tracks with the HD checkpoint |
| --- | ---: | ---: |
| Dripping Springs QM1 | 2,364 → 2,364 / 2,830 | 2,166 → 2,451 / 2,830 |
| San Diego QM14 | 1,087 → 1,071 / 1,180 | 1,081 → 1,081 / 1,180 |
| Curie QM8 | 291 → 291 / 417 | 310 → 310 / 417 |

These are replayed detector candidates with one-to-one position matches within 0.9 m at Dripping Springs and 1 m on the public clips. The public results cover early teleop excerpts. [Wide and close-up merge comparison runner](../work/benchmark/duplicate-handling/split_merge.py) · [San Diego original results](../work/benchmark/duplicate-handling/sd-original-split.json) · [Curie HD results](../work/benchmark/duplicate-handling/curie-hd-split.json)

The final wide-view fix completed the full 163-second Dripping Springs replay through the recorded-job API with both checkpoints. Each job produced six tracks across 1,630 sampled frames at the same match start. Both runs surfaced the same four opening suggestions as their baselines. The table scores the same 2,830 reviewed teleop samples after saving those suggestions in separate copies of the benchmark databases.

| Checkpoint | Correct team | Wrong team | No nearby track |
| --- | ---: | ---: | ---: |
| Original Team 2102 | 1,547 → 1,547 | 817 → 817 | 466 → 466 |
| HD fine-tune | 1,263 → 2,062 | 903 → 389 | 664 → 379 |

The final HD run removed 761 duplicate wide-view boxes, up from 715, and added 235 close-up candidates, up from 228. It took 181 seconds on the Mac while the original rerun ran alongside it. HD review clusters marked as needing review rose from 19 to 22. The HD checkpoint remains separate from the installed Team 2102 weights. This comparison covers one full replay with previously reviewed intervals and two cached public excerpts. [Full scores](../work/benchmark/duplicate-handling/full-comparison.json) · [HD job](../work/benchmark/duplicate-handling/fixed-hd/run.json) · [Original job](../work/benchmark/duplicate-handling/fixed-original/run.json)

## HD checkpoint on two more full replays

Both checkpoints ran through the recorded-job API with the current duplicate fix on Dripping Springs Finals 1 (640 × 360) and Sacramento Qual 21 (854 × 480). These matches are outside the HD fine-tune's Waco and Belton data. All four jobs completed 1,630 sampled frames over 163 seconds. Each pair used the same source, match start, crop, calibration, 10 Hz sampling, 960 px width cap, 0.50 confidence, and 0.55 detector NMS IoU. Dripping Springs used the existing venue calibration. Sacramento used an approximate field calibration because the main view clips the near corners, and its start was set from the footage. [Dripping Springs roster](https://frc-events.firstinspires.org/2026/TXDRI/playoffs/14) · [Sacramento roster](https://frc-events.firstinspires.org/2026/CASAC/qualifications/21)

I marked centers and alliance colors for clearly visible bumpers in 15 fixed frames per match before opening model outputs. The score pairs each label to at most one output of the same alliance within 16 pixels at a common 640 × 360 scale. Reported boxes include the app's merged and retained detections. An active track is a reported box with a track ID on that frame. The sample measures coverage for those labels. It does not measure false-positive rate or team-number accuracy.

| Match | Nearby reported boxes, original → HD | Nearby active tracks, original → HD |
| --- | ---: | ---: |
| Dripping Springs Finals 1 | 44 → 46 / 58 | 38 → 34 / 58 |
| Sacramento Qual 21 | 38 → 39 / 47 | 32 → 28 / 47 |
| Combined | 82 → 85 / 105 | 70 → 62 / 105 |

The original led active-track coverage in both matches at all three tested tolerances (12, 16, and 20 pixels). At the main tolerance, I found 14 reviewed observations where the original matched an active track and HD reported a same-alliance box nearby without a track ID. For example, at 109 seconds in Sacramento, HD reported the visible blue bumper with about 0.77 confidence and no track ID. Its blue tracks stopped publishing after 96.5 seconds. Full-replay projected track points also fell from 6,630 to 5,978 in Dripping Springs and from 4,614 to 4,571 in Sacramento. Those counts include outputs outside the reviewed frames and are diagnostics.

The previous Dripping Springs QM1 improvement did not carry over to these two replays. The original Team 2102 checkpoint remains installed. Attempts to retrieve complete Einstein, Johnson, and Dripping Springs Finals 2 footage returned HTTP 403 errors or partial downloads. [Reference labels](../work/benchmark/hd-holdout/labels.json) · [Scorer](../work/benchmark/hd-holdout/score.py) · [Full scores and job metadata](../work/benchmark/hd-holdout/comparison.json)

## Recovery after long occlusions

At 109 seconds in the Sacramento HD replay, the detector reported three on-field blue bumpers with confidence 0.69–0.77. Every retained blue slot had an off-field motion prediction. Their predicted normalized x positions were −2.26, 2.84 and 1.58. The wider recovery gates still missed the observed bumpers, and those occupied slots prevented new IDs from starting. [Replayed association trace](../work/benchmark/track-recovery/diagnose.log)

The calibrated bumper pipeline now clears the box and field motion filters after two seconds without an observation. The slot and its last observed position and box stay available to the existing association passes. The next match initializes the filters from the returned detection. Short gaps still extrapolate. Cached candidates let me compare the two-second rule with retiring lost IDs, admitting farther candidates, and varying the time cutoff. The two-second cutoff recovered the main late dropouts while retaining the existing distance gates and identity review events. [Sweep runner](../work/benchmark/track-recovery/sweep.py) · [Dripping Springs HD sweep](../work/benchmark/track-recovery/dri-finals-hd-sweep.json) · [Sacramento HD sweep](../work/benchmark/track-recovery/sac-hd-sweep.json)

I then reran both models through the recorded-job API on the same footage, calibration, time windows, and detection settings as the previous test. All four jobs completed the same 1,630 sampled frames per match. The score reuses the 105 frozen reference marks and the 16-pixel same-alliance matching rule.

| Match | HD active-track hits, before → after | Original Team 2102 active-track hits, before → after |
| --- | ---: | ---: |
| Dripping Springs Finals 1 | 34 → 43 / 58 | 38 → 42 / 58 |
| Sacramento Qual 21 | 28 → 40 / 47 | 32 → 37 / 47 |
| Combined | 62 → 83 / 105 | 70 → 79 / 105 |

HD improved at the 12-, 16-, and 20-pixel tolerances on both matches. In Sacramento it produced at least one projected blue track on 659 of the final 660 sampled frames (97.0 s onward), compared with zero before the change. The number of unresolved review clusters for HD changed from 31 to 20 in Dripping Springs and from 21 to 27 in Sacramento. The references check position and alliance color, so team numbering and identity continuity remain unmeasured. The two replays were also used to choose the recovery rule. [Matched counts and run metadata](../work/benchmark/track-recovery/comparison.json) · [Frozen references](../work/benchmark/hd-holdout/labels.json)

## Team numbers on the same two replays

I identified 97 of the 105 frozen bumper observations (54 at Dripping Springs and 43 at Sacramento) before reading the saved team assignments. I used readable numbers in the original and aligned 1080p main and corner-camera footage, then followed distinctive robot builds through the lower-resolution full replays. Team-published robot photos helped distinguish builds within an alliance. Eight uncertain observations were excluded from the team score. Fourteen of the 97 labels have readable bumper digits at the sampled time, mostly in auto. [Dripping Springs broadcast](https://www.youtube.com/watch?v=aFmKXCnLpgU) · [Sacramento broadcast](https://www.youtube.com/watch?v=e6BkyVPaI7E) · [Team photos on The Blue Alliance](https://www.thebluealliance.com/team/3035/2026) · [Team-number references](../work/benchmark/team-accuracy/team-references.json)

I first paired all visible reference centers one-to-one with saved same-alliance track points within 16 pixels at a common 640 × 360 scale. The 97 known references were then checked against the exact saved identity segment at that frame. The first condition uses the original automatic output after the recovery fix. For the second, I saved only independently verified opening assignments on copies of those jobs and rescored the same points. No teleop corrections were applied.

| Match and detector | Automatic: correct / wrong / missed | After opening confirmation: correct / wrong / missed |
| --- | ---: | ---: |
| Dripping Springs, Team 2102 | 5 / 37 / 12 | 19 / 23 / 12 |
| Dripping Springs, HD | 8 / 35 / 11 | 26 / 17 / 11 |
| Sacramento, Team 2102 | 25 / 10 / 8 | 27 / 8 / 8 |
| Sacramento, HD | 29 / 8 / 6 | 32 / 5 / 6 |

Among the 80 known observations with a nearby HD track, 37 (46%) received the right team automatically and 58 (73%) after opening confirmation. The original scored 30 of 77 (39%) automatically and 46 of 77 (60%) after confirmation. On the 14 readable-number anchors, HD moved from 6 to 12 correct and the original from 8 to 13. The selected frames do not measure team accuracy for every robot-second, and the same person reviewed the footage and adjudicated uncertain labels. Confirming the lineup reduces errors, with substantial later identity review still needed at Dripping Springs. The lineups were verified through the real API, including duplicate rejection, persisted confirmations, source video byte-range retrieval, and their appearance in team paths. [Full scores and sensitivity checks](../work/benchmark/team-accuracy/comparison.json) · [Opening references](../work/benchmark/team-accuracy/opening-references.json) · [Workflow checks](../work/benchmark/team-accuracy/workflow-checks.json)

## Opening bumper consensus and additional replays

The identity solver now counts each evidence row once, at the midpoint of its segment. Previously an event involving another slot could multiply that row's weight. Two or more agreeing, unique opening bumper reads at least 0.25 s apart now count as automatic evidence. A single read stays in the lineup suggestions. Saved manual assignments retain precedence, and automatic evidence leaves the lineup unconfirmed.

I recovered the native 1080p prefixes for 2025 Hopper Qual 2 and 2026 Hopper Qual 45. The downloads ended early, so the score covers auto and match-relative teleop seconds 18–47 and 23–51, respectively. I aligned the footage visually at multiple sampled frames with Team 2102's published hand tracks, fit the homography from their coordinate annotations at 60–110 s, and cropped to the main view. The before and after jobs ran through the recorded API with identical starts, detector, sampling at 10 Hz, and calibration. Their saved track positions matched exactly. I paired each visible hand label to at most one track within 1 m, independently of assigned team, then checked the predicted team and alliance. Missed tracks count against the denominator. [Hand-tracked references](https://github.com/Paradox2102/frc-vision-scorer/tree/main/data/eval/ground_truth) · [2025 Q2 video](https://www.youtube.com/watch?v=ym1CA03xWZ0) · [2026 Q45 video](https://www.youtube.com/watch?v=cZ6_RkIHOcw)

| Replay and phase | Correct before | Correct after | Missed, both runs |
| --- | ---: | ---: | ---: |
| 2025 Hopper Qual 2, auto | 51/472 | 465/472 | 6 |
| 2025 Hopper Qual 2, early teleop | 497/1,106 | 1,020/1,106 | 58 |
| 2026 Hopper Qual 45, auto | 494/1,060 | 695/1,060 | 363 |
| 2026 Hopper Qual 45, early teleop | 764/1,353 | 764/1,353 | 570 |

The directions held at 0.75 m and 1.25 m. On disposable copies of the runs, I confirmed five opening assignments in the 2025 replay and four in the 2026 replay, based on opening positions from the independent labels. The update matched the manually confirmed scores on both excerpts. Fresh API jobs persisted four or five automatic opening votes separately from manual pins. [Hopper comparisons and gate sensitivity](../work/benchmark/identity-accuracy/hopper-comparison.json)

I also reprocessed the earlier San Diego Qual 14 and Curie Qual 8 clips. For the regression comparison, I ran the old solver on copies of the new jobs with the new opening evidence removed, so the observations and all other evidence were fixed. San Diego went from 169 to 917 correct among 990 visible auto samples and 462 to 882 correct among 1,180 early teleop samples. Curie held at 646 of 959 in auto and 268 of 417 in early teleop. These are correlated observations from four replays and cover auto and early teleop. The final 2025 Hopper Q2 rerun reproduced the updated scores at all three distance gates after the suggestion persistence fixes. [San Diego and Curie regression scores](../work/benchmark/identity-accuracy/published-regression.json) · [Final persistence check](../work/benchmark/identity-accuracy/final-persistence-check.json)

## Recovering missed teleop tracks

Calibrated bumper tracking now lets the existing close-up views contribute weaker detections. After the normal associations and strong recovery pass, an unclaimed projected observation at confidence 0.30 or better may recover an existing same-alliance lost slot within a normalized field distance of 0.20. It cannot create a new slot through that pass. A rejected spawn for one alliance also no longer stops the other alliance from creating tracks. The detector still uses the existing full view and two overlapping crops. Tests cover the slot allocation bug, the recovery gate, and priority for strong detections.

I ran the four recordings again through the job API with the same source frames, detector weights, crop, timing, and original calibrations. The scores use the previous study's labeled auto and early-teleop windows. A field miss means no track within the same 1 m, one-to-one association to the reference. The image check independently pairs same-alliance track boxes with reference marks up to 45 source pixels apart.

| Replay | Visible teleop observations | Field misses, before → updated | Correct team, before → updated | Image matches, before → updated |
| --- | ---: | ---: | ---: | ---: |
| 2025 Hopper Qual 2 | 1,106 | 58 → 57 | 1,020 → 1,026 | 911 → 914 |
| 2026 Hopper Qual 45 | 1,353 | 570 → 561 | 764 → 773 | 902 → 909 |
| San Diego Qual 14 | 1,180 | 106 → 99 | 882 → 1,077 | 991 → 997 |
| Curie Qual 8 | 417 | 113 → 111 | 268 → 269 | 247 → 247 |

The field miss reductions held at 0.75 m and 1.25 m. San Diego's wrong-team count fell from 192 to four, accompanied by different solved team assignments on associated tracks. At Curie, one of the two additional field matches had the wrong team. Autonomous correct-team counts held or improved in the recorded reruns. The published references cover the available early teleop and are not labeled for all false-positive detections. Extra close-up views, wider weak recovery gates, and short-gap interpolation were explored in copies. The implemented update uses detector observations and no extra model passes per processed frame. [Recorded results and sensitivities](../work/benchmark/teleop-recovery/comparison.json) · [Candidate view tests](../work/benchmark/teleop-recovery/medium-trial.log)

At 2026 Hopper, 256 of the original 570 field misses had a reported track within 45 pixels of the corresponding image mark. I fit a second homography in an isolated job using only main-camera reference pairs from auto, then evaluated on held-out teleop. Compared with the same updated tracker using the original homography, the refit reduced field misses from 561 to 367 while same-alliance image matches changed from 909 to 904. Correct team and field matches rose from 773 to 979. The fit depends on labeled calibration points from this specific camera. The original saved calibration was left intact. [Miss audit](../work/benchmark/teleop-recovery/diagnosis.json) · [Isolated calibration tests](../work/benchmark/teleop-recovery/hopper26-calibrations.json)

## Camera calibration from AprilTags

AnyView can fit the main camera's pose and radial lens distortion from FRC field tags. The editor scans five nearby native-resolution frames with NAPA 0.6.1, shadow recovery, 16 px minimum size, and 0.8 sharpening. It uses directly decoded IDs with zero corrected bits and requires five or more stable, spatially spread tags. The user can choose the welded or AndyMark field layout and inspect the overlay before saving. Older homographies and the point-pair editor continue to support manual calibration. [WPILib field data and attribution](../server/app/field_layouts/README.md)

I reran the same four windows through the recorded job API on isolated copies. For the tag calibrations, the scan was centered five seconds after match start. The pose fit saw only tag corners and official field coordinates. Teleop field labels were held out. The detector, tracker settings, source frames, and main-camera crop matched the preceding teleop recovery test. The field-miss rule is the same one-to-one 1 m gate. Median camera error uses the hand-marked image coordinates directly, before detection and tracking.

| Replay | Stable NAPA tags | Median camera error, saved → tag fit | Teleop field misses, saved → tag fit | Correct team, saved → tag fit |
| --- | ---: | ---: | ---: | ---: |
| 2025 Hopper Qual 2 | 3 | 0.05 m, saved fit | 57 → 57 | 1,026 → 1,026 |
| 2026 Hopper Qual 45 | 6 | 0.18 → 0.15 m | 561 → 350 | 773 → 995 |
| San Diego Qual 14 | 7 | 0.04 → 0.33 m | 99 → 95 | 1,077 → 1,063 |
| Curie Qual 8 | 6 | 0.06 → 0.15 m | 111 → 100 | 269 → 288 |

The camera fit reduced held-out Hopper 2026 mark errors over 1 m from 350 to 42. Its same-alliance image coverage held close at 909 versus 906 matches within 45 px, so the main gain was better field projection. Curie gained 19 correctly named field matches, while its saved calibration retained a lower median camera error. San Diego's saved calibration retained the better camera error and team assignments. The 2025 clip lacked enough stable tags, so its rerun used the saved map. [Recorded comparison](../work/benchmark/tag-calibration/comparison.json)

On the same scans, OpenCV ArUco with subpixel refinement and exact decoding produced stable tag counts of 0, 3, 6, and 1 in table order. It met the pose-fit requirements only at San Diego. NAPA met them on three clips. That difference supports NAPA as an automatic scan option. The saved calibration comparison supports keeping the choice explicit. [Detector comparison](../work/benchmark/tag-calibration/detector-comparison.json)

### Expanded broadcast check

New calibrations open in AprilTags mode. The editor still requires a recording, an accepted scan and an explicit save. The manual point picker is available when the scan fails.

I ran the real calibration preview endpoint against 15 additional 2026 match recordings in an isolated database. Sacramento Qual 21 and Dripping Springs Finals 1 provided full recordings sampled at seven points each. Ten Waco and three Belton excerpts provided four selected centers each. All 66 scan windows used the existing main-camera crop and default welded layout. None contained the five stable, spread tags needed for a fit. Sacramento produced some individual exact decodes. OpenCV ArUco also produced no usable fit in the first scan window of each recording. In a separate trial, lowering the native minimum tag size to 10 px or doubling the crop found no usable fit in the first two windows per recording. These results measure fit availability on the available broadcast crops. They provide no new field-space accuracy estimate. The benchmark left all production calibrations and source recordings intact. [Per-window results](../work/benchmark/tag-calibration-expanded/results.json) · [Small-tag trial](../work/benchmark/tag-calibration-expanded/small-tag-experiment.json)

### Paired resolution and side-camera check

I tested native 1080p prefixes from Sacramento Qual 21, Dripping Springs Final 1, Hopper Qual 45, San Diego Qual 14 and Curie Qual 8. The production NAPA endpoint scanned native frames and in-memory 720p and 360p downscales of the same frames. All three resolutions used the same scan times and normalized crops. I used the fixed main and two inset crops independently, so a tag in one camera could never enter another camera's fit.

| Video width | Main-view fits | Side-view fits |
| --- | ---: | ---: |
| 1920 px | 12/15 | 0/30 |
| 1280 px | 8/15 | 0/30 |
| 640 px | 0/15 | 0/30 |

Sacramento's main view passed all three native scans. The Curie right panel decoded five stable tags at native quality, and all three fits rejected their clustered arrangement. These counts measure usable fits per scan, so multiple scans from the same video share a camera. [Per-scan results](../work/benchmark/tag-calibration-hd/results.json)

Side-camera fitting uses the inset's local lens center and translates the result back to full-video coordinates. A regression test places a synthetic camera's principal point beyond 75% of the composite frame width, then checks held-out bumper positions after saving and reloading the calibration. The main and side crops must be non-overlapping and belong to the same event. Fusion uses a 0.55 m duplicate gate and searches a configured side view only while the main detections have open alliance slots. Large calibration errors or an inset that changes camera mid-match can invalidate those assumptions.

I also ran two recorded jobs through the queue with Team 2102's detector on a controlled composite made from Curie broadcast frames. The composite moves a copy of the main camera to a second panel and obscures half of the top panel. Each panel had a separately saved calibration; the known transform made it possible to check duplicate suppression and source-video box offsets. The jobs tracked 139 observations from the main panel alone and 182 with fusion over 60 sampled frames. The fused job retained 45 side observations and suppressed 108 same-alliance duplicate candidates. This verifies the fusion path on real pixels under known geometry. Native inset-camera positioning accuracy still needs a separately surveyed calibration. [Fusion replay report](../work/benchmark/tag-calibration-hd/fusion-replay.json)

### Native inset fusion on Curie Qual 8

Four recorded jobs ran on the original 1920×1080 Curie Qual 8 broadcast with the genuine left and right camera insets. Each used the same Team 2102 detector, main calibration, start frame and 330 sampled frames. Only the selected inset calibrations differed. I scored tracks against Team 2102's published visible field positions for five robots, with one-to-one matching within each alliance. The score measures field coverage through match second 32. It does not measure assigned team numbers, later teleop or the false-positive rate over the whole field. [Source labels](../work/benchmark/curie/label-urls.txt) · [Job metadata](../work/benchmark/native-side-fusion/curie/jobs.json)

| Cameras | Auto misses / 959 | Early teleop misses / 417 | All scored misses / 1,526 | Job wall time |
| --- | ---: | ---: | ---: | ---: |
| Main only | 288 | 100 | 418 | 96 s |
| Main + left | 286 | 116 | 432 | 120 s |
| Main + right | 249 | 102 | 356 | 106 s |
| All three | 251 | 123 | 379 | 127 s |

At a 1 m matching radius the right inset prevented 62 net misses across the excerpt, or 15% of the main-only miss count. It helped in auto and added two misses in early teleop. At a tighter 0.75 m radius it prevented 12 net misses across the excerpt and added 16 in early teleop. Adding both insets increased early-teleop misses at all three tested radii. For the 1,040 observations matched by both main-only and main-plus-right, the 90th-percentile error held at 0.61 m. Including the extra observations brought the right configuration's 90th-percentile error to 0.73 m. Wall times are sequential measurements from one run per configuration on the Mac. [All matching radii and details](../work/benchmark/native-side-fusion/comparison.json)

The right inset visibly recovered 2724 during auto, including at match second 6.0. At 30.3 seconds, the all-camera run gave 6773 two tracks with projected positions 1.48 m apart, beyond the 0.55 m duplicate radius. Both insets together added 308 detector candidates and suppressed 169 possible duplicates before tracking. The checked duplicate is one example from a small set of geometrically flagged pairs. [Recovery frames](../work/benchmark/native-side-fusion/gains-detail.jpg) · [Duplicate frames](../work/benchmark/native-side-fusion/potential_duplicates-detail.jpg)

The production NAPA fit rejects these insets for insufficient tag coverage. For the benchmark I used a separate fit with a fixed lens center for each inset, using four decoded tags on the left and five on the right. Both fit their visible tag corners to 0.26 px RMS. Withholding one right-side tag made the fit unstable. Thirteen approximate bumper marks at times outside the tag-fit frame had median field errors of 0.56 m on the right (seven marks) and 2.01 m on the left (six marks). Three left marks of the same robot projected outside the field. The small sample includes repeated observations and shows why low tag residual alone is insufficient to enable a camera. [Fit diagnostics](../work/benchmark/native-side-fusion/curie/calibration-diagnostics.json) · [Bumper marks](../work/benchmark/native-side-fusion/side-landmarks.json)

### Duplicate handling at side-camera crop edges

A partial bumper can move the projected center much farther in a shallow side view than in the main view. Fusion still checks a 0.55 m radius. For a bumper near a horizontal inset edge, it also checks nearby anchor positions along the same camera sightline, with an additional reach capped at 1.5 m. The extra check requires an unused, confident main-view match on the same alliance. A tight match takes priority within each inset so a wide match cannot claim a second side observation for the same main robot. Applying the extended check to all side boxes increased misses in the Curie trial, so it was restricted to crop edges.

I used three native 1080p broadcast excerpts with published position labels. Curie and Hopper Qual 45 used both side insets. San Diego Qual 14 used the left inset. The main fit, source frames and detector settings stayed fixed in each comparison. Curie reused its earlier experimental side fits. Hopper and San Diego used poses estimated from stable tags on their own recording, assuming Curie's inset intrinsics. The field-label score tests coverage in these excerpts and does not establish a full-match false-positive rate or validate production tag calibration for narrow insets.

| Replay | Sampled frames | Rejected as potential duplicates | Position misses at 1 m |
| --- | ---: | ---: | ---: |
| Curie Qual 8 | 330 | 169 → 175 | 379 → 379 |
| Hopper Qual 45 | 523 | 678 → 682 | 723 → 723 |
| San Diego Qual 14 | 475 | 0 → 0 | 169 → 169 |

All six jobs ran the detector on the original footage. Labeled coverage was identical at 0.75, 1, and 1.25 m in auto and early teleop as well as across each scored excerpt. The Curie fix removed team 6773's extra side track over four consecutive samples at match seconds 30.3–30.6 while keeping the same main track. The Hopper audit identified the same team 401 bumper in both views 1.19 m apart. San Diego passed 157 left camera boxes to the tracker, which assigned none of them to tracks in this run. The rejection counts measure per-frame detector boxes. [Paired results](../work/benchmark/side-dedup/comparison.json) · [Curie crops](../work/benchmark/side-dedup/curie-audit.jpg) · [Hopper crops](../work/benchmark/side-dedup/hopper-audit.jpg)

### Side-camera calibration for teleop

The side-view AprilTag scan now searches up to 12 seconds away for additional exact decodes. A distant frame must share at least two stable tags with the selected view, and their corners must agree. When a low end camera sees tags at two heights and across a useful portion of the field width, a fixed inset center and one radial coefficient can fit the close-up. The fitter checks the pose and the inverse lens over the inset extent. The saved map supplies side detections only within its half of the field.

I scanned and replayed the original three excerpts with the production calibration and recorded-job APIs. Curie's right inset saved a 0.35 px tag fit with five stable tags. Its other inset, Hopper's two insets, and San Diego's two insets were rejected for too few tags. The Hopper rerun used its previously fitted right inset alone, selected after comparing the original per-view results on the same footage. San Diego used its main camera only. The main-only comparison used the same recorded detector outputs and identical frame indices in the tracking pipeline.

| Match | Labeled early teleop positions | Main only misses at 1 m | Previous fusion misses | Retest misses |
| --- | ---: | ---: | ---: | ---: |
| Curie Qual 8 | 417 | 100 | 123 | 77 |
| Hopper Qual 45 | 1,353 | 350 | 423 | 320 |
| San Diego Qual 14 | 1,224 | 99 | 99 | 99 |

Curie's previous right-only map missed 102 early-teleop observations at 1 m on the same detector outputs, versus 77 with the new fit. The new map added 23 labeled observations compared with main-only. All 23 were from the side view, with no main-only matches lost. Visual crops verify team 2724, stopped near the edge of the field, across representative samples between 23.0 and 25.5 seconds. Gains held at 0.75 m and 1.25 m, and Curie's auto misses also fell from 251 with both previous maps to 218 with the new map. The separate sensitivity check on seven approximate hand-clicked bumper points got worse, with median error increasing from 0.56 to 1.41 m. The score demonstrates tracking coverage for the detector's boxes on these excerpts. It does not establish a more accurate geometric map for arbitrary points or camera setups. [Scores](../work/benchmark/side-teleop/scores.json) · [Curie scan and save](../work/benchmark/side-teleop/curie/scans.json) · [Verified recovery crops](../work/benchmark/side-teleop/curie-teleop-gains.jpg)

### Complete-match teleop replication

The five new 1080p recordings were Curie qualifications 16, 27, and 48 and Hopper qualifications 12 and 26. None supplied five stable exact tags in an inset across either of the two calibration scans. I registered the previous Curie right-inset map to Qual 16 and Qual 27 and the older experimental Hopper right map to Qual 26. Four shared AprilTags estimated each image-space translation. Independently matched scene features verified the same translation at source times 36, 78, 120, and 162 s. Qual 48 stopped matching the reference framing later in teleop. Qual 12 had no usable shared tags in the right inset. Both were excluded from the replay comparison. Registration is an offline benchmark step.

Each paired run processed the match from opening through the final countdown at 10 Hz through the recorded-job endpoint. The paired main-only tracker reused the exact same detector outputs for the main camera and its recovery tiles. I hand-marked visible bumpers in the main broadcast at 12 predetermined video times from 36 to 168 s for the three new paired matches. The primary map projects those image marks to field points. This is a sparse same-alliance position test and excludes obscured or uncertain bumpers. The complete broadcasts of Curie Qual 8 and Hopper Qual 45 extend the earlier tests using published position labels. In Curie, the complete download matches the earlier clip to within one frame at the sampled alignment checks. The Hopper prefix frames matched pixel-for-pixel.

| New complete broadcast | Labeled positions | Main-only misses at 1 m | Right-inset misses at 1 m |
| --- | ---: | ---: | ---: |
| Curie Qual 16 | 54 | 13 | 15 |
| Curie Qual 27 | 50 | 13 | 17 |
| Hopper Qual 26 | 52 | 14 | 17 |

The three new full replays sampled 1,680 frames each. Fusion did not improve the number of positions matched on any of the new matches at 0.75, 1, or 1.25 m. The fixed samples test visible positions at multiple points in teleop. A side camera can still recover a robot that is fully hidden from the main view, which this sparse comparison cannot count. [Markings and scores](../work/benchmark/side-full/results.json) · [Curie Qual 16 official replay](https://frc-events.firstinspires.org/2026/CURIE/qualifications/16) · [Curie Qual 27 official replay](https://frc-events.firstinspires.org/2026/CURIE/qualifications/27) · [Hopper Qual 26 official replay](https://frc-events.firstinspires.org/2026/HOPPER/qualifications/26)

Curie Qual 8 preserved the early-window gain of 23 observations. From 32 s onward, misses rose from 1,985 to 2,240 at the 1 m gate. Across all of teleop, fusion gained 123 labels and lost 355 that main-only tracking had matched. In the fused output, 290 of those 355 labels still had an unassigned same-alliance main detection within 1 m. The same pattern was visible at source second 72 in Qual 16 and second 108 in Qual 27. A nearby exported box is supporting evidence of an association failure. It does not prove the box belongs to the same robot in crowded play. [Association diagnostics](../work/benchmark/side-full/lost-main-boxes.json)

| Complete broadcast with published labels | Labeled teleop positions | Main-only misses at 1 m | Right-inset misses at 1 m |
| --- | ---: | ---: | ---: |
| Curie Qual 8 | 6,479 | 2,091 | 2,323 |
| Hopper Qual 45 | 7,047 | 1,592 | 1,612 |

Hopper Qual 45 also kept its early gain of 30 positions. From match second 51 onward it had 50 additional misses, leaving a net regression of 20 over full teleop. Both dense comparisons regressed across full teleop at 0.75, 1, and 1.25 m. The dense sample contains repeated observations of the same robots, as in the earlier short windows. The new calibration was used on the three Curie matches; both Hopper comparisons used the existing experimental right map. [Published-label scores](../work/benchmark/side-full/dense-results.json) · [Curie Qual 8 official replay](https://frc-events.firstinspires.org/2026/CURIE/qualifications/8) · [Hopper Qual 45 official replay](https://frc-events.firstinspires.org/2026/HOPPER/qualifications/45)

### Main-camera track assignment during fusion

The main camera and its recovery tiles now supply the only inputs to ByteTrack. A separate pass adds eligible inset detections to empty slots on each frame. It can carry an inset observation through a gap without changing the main tracker's motion, confidence or slot allocation. An expired inset-only claim can be reused after a gap. An ambiguous provisional handoff gets an identity segment boundary, and the main lineup prior begins in the first segment with a main observation.

I reused the five complete source videos, camera calibrations, sampling times and detector settings from the previous comparison. The paired main-only tracker used the exact main detections supplied to the production replay. For every frame, the benchmark checks that main-camera output with fusion enabled equals the paired main-only output, including track IDs, box and field coordinates, and unassigned detections. It separately compares persisted main points after station remapping and checks for duplicate slot assignments.

All 8,385 sampled frames passed the exact comparison. All 32,110 assigned main observations also matched the saved points after remapping. The inset pass added 1,129 observations to vacant slots across the full runs.

| Replay | Labeled positions | Main only misses at 1 m | Previous fusion misses | Revised fusion misses |
| --- | ---: | ---: | ---: | ---: |
| Curie Qual 16 | 54 | 13 | 15 | 13 |
| Curie Qual 27 | 50 | 13 | 17 | 13 |
| Hopper Qual 26 | 52 | 14 | 17 | 14 |
| Curie Qual 8 | 6,479 | 2,091 | 2,323 | 2,008 |
| Hopper Qual 45 | 7,047 | 1,592 | 1,612 | 1,411 |

The three hand-labeled comparisons retained main-only coverage. Curie Qual 8 and Hopper Qual 45 gained 83 and 181 matches from the side camera, respectively, without losing any positions previously matched by the main view at 1 m. The two improvements held at 0.75 m and 1.25 m. In samples with complete alliance labels, the unmatched point count increased by 3 and 8, respectively. These scores measure same-alliance position coverage. [Full results](../work/benchmark/side-assignment/results.json)

### Suppressing side boxes that duplicate current main tracks

The first camera-fusion check compares raw detections before the tracker runs. A second check now skips an inset candidate within 0.70 m of a current same-alliance main observation after smoothing, before the candidate can claim a side slot. This check uses current observations, so a coasting track still has a chance to recover through the inset.

The two published-label replays kept every previously matched teleop label at 0.75, 1 and 1.25 m. At 1 m, Curie Qual 8 kept 83 recoveries over main-only and had three unmatched side positions before and after. Hopper Qual 45 kept 181 recoveries and went from eight unmatched side positions to five. The unmatched metric counts side observations that could not be paired within the radius on frames with complete alliance labels. It includes localization errors, such as the visible 6497 bumper in Curie at 140.5 s. The labeled autonomous portions also kept their matched positions at all three radii.

All five full native jobs completed with the same source files, calibration records, detector settings and sample frames. Fusion matched the corresponding main-only track output across all 8,385 frames and 32,128 saved main observations. Curie Qual 16, Curie Qual 27 and Hopper Qual 26 tied their current main-only coverage at each radius. Curie Qual 16 and Hopper Qual 26 produced different raw detector outputs from the earlier jobs despite identical inputs and settings. At 0.75 m, Curie Qual 16 moved from 20 to 21 misses in both main-only and fused output. Hopper Qual 26 moved from 14 to 13 in both outputs at 1 m and 1.25 m. The two full jobs whose waiters timed out still completed, and their main output matched the archived paired main-only output exactly. [Scores and cross-run comparisons](../work/benchmark/side-precision/results.json)

### Side-camera fits with marked distant tags

Across 23 sampled frames per clip, small-tag recovery, 2× upscaling and a temporal median recovered the same tag IDs. The off-hub tags are visible but their payloads are too small to read. I identified four to six additional static tag centers by their field positions, following the [Team 2102 corner-camera procedure](https://github.com/Paradox2102/frc-vision-scorer/blob/9f2f9e97d698e4391d5818d0a852c2e3691dbe27/docs/corner-camera-calibration.md). The marked fit uses those centers alongside decoded NAPA corners. It selects among radial-lens fits by withholding each marked center in turn. Fusion uses the measured image-space error to bound its near-duplicate check. Robot labels did not participate in fitting.

Four of five marked fits passed, with mean withheld tag errors of 1.31 to 2.30 px. Curie Qual 27 retained its earlier fit after the marks failed validation. For each full recorded job, the second run replayed all detector calls cached in the first run, including the wide view, recovery tiles and genuine native inset. The saved main output matched across all 8,385 frames and 32,111 main points. The three spot-labeled matches held their 12-frame-sample coverage at all three scoring distances.

| Match | Unmatched side observations at 1 m, before → after | Extra teleop matches over main only at 1 m, before → after |
| --- | ---: | ---: |
| Curie Qual 8 | 3 → 1 | 83 → 93 |
| Hopper Qual 45 | 5 → 5 | 181 → 183 |

At 1 m, 14 additional positions matched and two previously matched positions missed, for a net gain of 12. The improvements were +6 matches at 0.75 m and +11 at 1.25 m. The labeled autonomous count gained one on Curie and lost one on Hopper at each radius. Marked fits are opt-in in the calibration editor. Tests ran in separate job databases. [Full replay results](../work/benchmark/side-alignment/results.json)
