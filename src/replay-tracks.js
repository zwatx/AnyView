// Saved identity segments use station-ordered IDs. Join them to the video
// detector's provisional IDs by exact observations from the same frame.
export function replayTrackMap(frames, anchors) {
  const wanted = new Set(anchors.map((anchor) => anchor.frame_index));
  const framesByIndex = new Map();
  for (const frame of frames) {
    if (wanted.has(frame.frame_index)) framesByIndex.set(frame.frame_index, frame.detections);
  }

  const storedByVideo = new Map();
  const videoByStored = new Map();
  for (const anchor of anchors) {
    if (anchor.bbox?.length !== 4) continue;
    const detections = framesByIndex.get(anchor.frame_index) || [];
    const matches = detections.filter((box) => box.track_id != null && box.label === anchor.alliance
      && box.bbox?.length === 4 && box.bbox.every((coordinate, i) => coordinate === anchor.bbox[i]));
    if (matches.length !== 1) continue;
    const videoId = matches[0].track_id;
    const storedId = anchor.track_id;
    if (!storedByVideo.has(videoId)) storedByVideo.set(videoId, new Set());
    if (!videoByStored.has(storedId)) videoByStored.set(storedId, new Set());
    storedByVideo.get(videoId).add(storedId);
    videoByStored.get(storedId).add(videoId);
  }

  const result = new Map();
  for (const [videoId, candidates] of storedByVideo) {
    const [storedId] = candidates;
    if (candidates.size === 1 && videoByStored.get(storedId).size === 1) result.set(videoId, storedId);
  }
  return result;
}
