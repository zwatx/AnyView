import assert from "node:assert/strict";
import test from "node:test";
import { replayTrackMap } from "../src/replay-tracks.js";

const left = [10, 20, 30, 40];
const right = [50, 60, 70, 80];
const videoBox = (track_id, bbox, label = "red") => ({ track_id, bbox, label });
const anchor = (track_id, frame_index, bbox, alliance = "red") => ({ track_id, frame_index, bbox, alliance });

test("a legacy recording joins detector slots to reordered station tracks", () => {
  const frames = [{ frame_index: 42, detections: [videoBox(1, left), videoBox(2, right), videoBox(4, left, "blue")] }];
  const anchors = [anchor("job_2", 42, left), anchor("job_1", 42, right), anchor("job_4", 42, left, "blue")];

  assert.deepEqual(replayTrackMap(frames, anchors), new Map([[1, "job_2"], [2, "job_1"], [4, "job_4"]]));
});

test("ambiguous and missing anchors never produce a team lookup", () => {
  const frames = [
    { frame_index: 42, detections: [videoBox(1, left), videoBox(3, right)] },
    { frame_index: 43, detections: [videoBox(1, left), videoBox(2, right), videoBox(3, right)] },
    { frame_index: 44, detections: [videoBox(2, left)] },
  ];
  const anchors = [anchor("job_1", 42, left), anchor("job_2", 43, left), anchor("job_3", 43, right),
    anchor("job_2", 44, left), anchor("job_3", 47, right)];

  assert.equal(replayTrackMap(frames, anchors).size, 0);
});
