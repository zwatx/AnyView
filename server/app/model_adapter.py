from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import threading

import numpy as np
import cv2


@dataclass
class Detection:
    bbox: tuple[float, float, float, float]
    confidence: float
    class_id: int
    label: str = "robot"
    field_x: float | None = None
    field_y: float | None = None


class OnnxModelAdapter:
    """Thin optional ONNX Runtime wrapper for the remote inference service.

    Local competition installs should not normally run this. It exists so the
    same server code can be deployed remotely with GPU/CPU ONNX Runtime.
    """

    def __init__(self, model_path: Path, labels: list[str] | None = None) -> None:
        self.model_path = model_path
        self.labels = labels or ["robot"]
        self._run_lock = threading.Lock()
        try:
            import onnxruntime as ort
            self.session = ort.InferenceSession(
                str(model_path),
                providers=ort.get_available_providers(),
            )
        except Exception as exc:
            raise RuntimeError(f"Failed to load ONNX model {model_path}: {exc}") from exc

        self.input_name = self.session.get_inputs()[0].name
        input_shape = self.session.get_inputs()[0].shape
        self.input_height = input_shape[2] if len(input_shape) >= 4 else 640
        self.input_width = input_shape[3] if len(input_shape) >= 4 else 640

    def _preprocess(self, frame: np.ndarray) -> tuple[np.ndarray, float, float, int, int]:
        h, w = frame.shape[:2]
        scale = min(self.input_height / h, self.input_width / w)
        new_w, new_h = int(w * scale), int(h * scale)
        # model is trained on RGB; OpenCV frames arrive BGR
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        # centered letterbox, matching Ultralytics training preprocessing
        pad_x = (self.input_width - new_w) // 2
        pad_y = (self.input_height - new_h) // 2
        padded = np.full((self.input_height, self.input_width, 3), 114, dtype=np.uint8)
        padded[pad_y:pad_y + new_h, pad_x:pad_x + new_w] = resized
        blob = padded.astype(np.float32) / 255.0
        blob = blob.transpose(2, 0, 1)[np.newaxis]
        return blob, scale, scale, pad_x, pad_y

    def _postprocess(
        self,
        output: np.ndarray,
        scale_x: float,
        scale_y: float,
        pad_x: int,
        pad_y: int,
        confidence: float,
        iou_threshold: float,
    ) -> list[Detection]:
        if output.ndim == 3:
            output = output[0]
        if output.shape[0] < output.shape[1]:
            output = output.T

        detections: list[Detection] = []
        for row in output:
            if len(row) >= 6:
                cx, cy, w, h = row[0], row[1], row[2], row[3]
                class_scores = row[4:]
                class_id = int(np.argmax(class_scores))
                conf = float(class_scores[class_id])
            else:
                continue

            if conf < confidence:
                continue

            x1 = (cx - w / 2 - pad_x) / scale_x
            y1 = (cy - h / 2 - pad_y) / scale_y
            x2 = (cx + w / 2 - pad_x) / scale_x
            y2 = (cy + h / 2 - pad_y) / scale_y

            label = self.labels[class_id] if class_id < len(self.labels) else "robot"
            detections.append(Detection(
                bbox=(float(x1), float(y1), float(x2), float(y2)),
                confidence=conf,
                class_id=class_id,
                label=label,
            ))

        if detections and iou_threshold < 1.0:
            detections = self._nms(detections, iou_threshold)

        return detections

    # two distinct robots never overlap this much; near-identical boxes with
    # different classes are the same robot detected as both red and blue
    CROSS_CLASS_DEDUP_IOU = 0.8

    @classmethod
    def _nms(cls, dets: list[Detection], threshold: float) -> list[Detection]:
        # per-class NMS: a red and a blue robot pressed together (defense)
        # legitimately overlap heavily and must not suppress each other
        kept: list[Detection] = []
        for class_id in {d.class_id for d in dets}:
            kept.extend(cls._nms_single([d for d in dets if d.class_id == class_id], threshold))
        return cls._nms_single(kept, cls.CROSS_CLASS_DEDUP_IOU)

    @staticmethod
    def _nms_single(dets: list[Detection], threshold: float) -> list[Detection]:
        if not dets:
            return dets
        boxes = np.array([d.bbox for d in dets])
        scores = np.array([d.confidence for d in dets])
        x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
        areas = (x2 - x1) * (y2 - y1)
        order = scores.argsort()[::-1]
        keep = []
        while order.size > 0:
            i = order[0]
            keep.append(i)
            if order.size == 1:
                break
            xx1 = np.maximum(x1[i], x1[order[1:]])
            yy1 = np.maximum(y1[i], y1[order[1:]])
            xx2 = np.minimum(x2[i], x2[order[1:]])
            yy2 = np.minimum(y2[i], y2[order[1:]])
            w = np.maximum(0, xx2 - xx1)
            h = np.maximum(0, yy2 - yy1)
            inter = w * h
            iou = inter / (areas[i] + areas[order[1:]] - inter)
            inds = np.where(iou <= threshold)[0]
            order = order[inds + 1]
        return [dets[i] for i in keep]

    def predict(
        self,
        frame: np.ndarray,
        confidence: float = 0.5,
        iou_threshold: float = 0.45,
        flip_tta: bool = False,
    ) -> list[Detection]:
        # ONNX Runtime sessions are reusable, but serializing a model's calls
        # avoids multiplying its own internal CPU pools across batch/watch jobs.
        with self._run_lock:
            blob, sx, sy, px, py = self._preprocess(frame)
            outputs = self.session.run(None, {self.input_name: blob})
            detections = self._postprocess(outputs[0], sx, sy, px, py, confidence, iou_threshold)
            if flip_tta:
                # a horizontally mirrored pass catches robots the first pass
                # misses (~10% recall gain); duplicates merge in the final NMS
                w = frame.shape[1]
                blob, sx, sy, px, py = self._preprocess(cv2.flip(frame, 1))
                outputs = self.session.run(None, {self.input_name: blob})
                for det in self._postprocess(outputs[0], sx, sy, px, py, confidence, iou_threshold):
                    x1, y1, x2, y2 = det.bbox
                    det.bbox = (w - x2, y1, w - x1, y2)
                    detections.append(det)
                detections = self._nms(detections, iou_threshold)
        return detections
