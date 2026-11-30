from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any
from collections import Counter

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
    view_id: str | None = None


class OnnxModelAdapter:
    """Run a local YOLO-format ONNX model on OpenCV frames."""

    centered_letterbox = False

    def __init__(self, model_path: Path, labels: list[str] | None = None) -> None:
        self.model_path = model_path
        self.labels = labels or ["robot"]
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
        resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_LINEAR).astype(np.uint8, copy=False)
        pad_x = (self.input_width - new_w) // 2 if self.centered_letterbox else 0
        pad_y = (self.input_height - new_h) // 2 if self.centered_letterbox else 0
        # Populate the model's contiguous RGB layout directly. Normalizing
        # before copying keeps padding and channel values bit-for-bit equal.
        normalized = cv2.dnn.blobFromImage(resized, swapRB=True)
        normalized /= 255.0
        blob = np.full((1, 3, self.input_height, self.input_width), np.float32(114) / 255.0, dtype=np.float32)
        blob[:, :, pad_y:pad_y + new_h, pad_x:pad_x + new_w] = normalized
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
        if output.shape[1] < 6:
            return []

        class_scores = output[:, 4:]
        class_ids = np.argmax(class_scores, axis=1)
        scores = class_scores[np.arange(class_ids.size), class_ids]
        detections: list[Detection] = []
        for i in np.flatnonzero(scores.astype(np.float64) >= confidence):
            cx, cy, w, h = output[i, :4]
            class_id = int(class_ids[i])
            x1 = (cx - w / 2 - pad_x) / scale_x
            y1 = (cy - h / 2 - pad_y) / scale_y
            x2 = (cx + w / 2 - pad_x) / scale_x
            y2 = (cy + h / 2 - pad_y) / scale_y

            label = self.labels[class_id] if class_id < len(self.labels) else "unknown"
            detections.append(Detection(
                bbox=(float(x1), float(y1), float(x2), float(y2)),
                confidence=float(scores[i]),
                class_id=class_id,
                label=label,
            ))

        if detections and iou_threshold < 1.0:
            detections = self._nms(detections, iou_threshold)

        return detections

    @staticmethod
    def _nms(dets: list[Detection], threshold: float) -> list[Detection]:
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
    ) -> list[Detection]:
        blob, sx, sy, px, py = self._preprocess(frame)
        outputs = self.session.run(None, {self.input_name: blob})
        return self._postprocess(outputs[0], sx, sy, px, py, confidence, iou_threshold)


class BumperOnnxModelAdapter(OnnxModelAdapter):
    """Team 2102's YOLO bumper detector uses a centered letterbox."""

    centered_letterbox = True


class RFDetrModelAdapter:
    """Optional RF-DETR adapter for local PyTorch checkpoints."""

    def __init__(self, checkpoint_path: Path, labels: list[str] | None = None, variant: str = "small") -> None:
        self.checkpoint_path = checkpoint_path
        self.labels = labels or ["red", "blue"]
        self.variant = variant.strip().lower()
        self.class_labels = self._load_checkpoint_class_labels(checkpoint_path)
        self.last_class_counts: dict[int, int] = {}
        self.last_label_counts: dict[str, int] = {}
        os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
        try:
            import torch
            from rfdetr import RFDETRLarge, RFDETRSmall
        except Exception as exc:
            raise RuntimeError(
                "RF-DETR local inference is not installed. Run `pip install -r requirements.txt` "
                f"in a Python 3.10-3.12 environment. Import error: {exc}"
            ) from exc

        self.torch = torch
        if hasattr(torch, "set_float32_matmul_precision"):
            torch.set_float32_matmul_precision("high")
        self.device = self._best_device(torch)
        model_class = RFDETRLarge if self.variant == "large" else RFDETRSmall
        try:
            self.model = model_class(pretrain_weights=str(checkpoint_path), device=self.device)
        except TypeError:
            self.model = model_class(pretrain_weights=str(checkpoint_path))
            self._move_model_to_device()
        except Exception as exc:
            raise RuntimeError(f"Failed to load RF-DETR {self.variant} checkpoint {checkpoint_path}: {exc}") from exc

        self.optimized = False
        self.optimize_error: str | None = None
        self._optimize_for_apple_silicon()

    @staticmethod
    def _best_device(torch: Any) -> str:
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
        if torch.cuda.is_available():
            return "cuda"
        return "cpu"

    @staticmethod
    def _normalize_class_label(label: object) -> str:
        value = str(label or "").strip().lower().replace("_", " ").replace("-", " ")
        has_red = "red" in value
        has_blue = "blue" in value
        if has_red and not has_blue:
            return "red"
        if has_blue and not has_red:
            return "blue"
        return "robot"

    @classmethod
    def _load_checkpoint_class_labels(cls, checkpoint_path: Path) -> dict[int, str]:
        try:
            import torch
            checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
        except Exception:
            return {}

        args = checkpoint.get("args") if isinstance(checkpoint, dict) else None
        class_names = args.get("class_names") if isinstance(args, dict) else None
        if not isinstance(class_names, (list, tuple)):
            return {}

        labels: dict[int, str] = {}
        for class_id, class_name in enumerate(class_names):
            label = cls._normalize_class_label(class_name)
            if label in {"red", "blue"}:
                labels[class_id] = label
        return labels

    def _label_for_class_id(self, class_id: int) -> str:
        if class_id in self.class_labels:
            return self.class_labels[class_id]

        # Some exports strip a background/mixed class and become zero-indexed.
        if (class_id + 1) in self.class_labels and 0 not in self.class_labels:
            return self.class_labels[class_id + 1]

        if 0 <= class_id < len(self.labels):
            return self._normalize_class_label(self.labels[class_id])
        return "robot"

    def _move_model_to_device(self) -> None:
        candidate = getattr(self.model, "model", None)
        if hasattr(candidate, "to"):
            candidate.to(self.device)

    def _optimize_for_apple_silicon(self) -> None:
        if not hasattr(self.model, "optimize_for_inference"):
            return
        dtype = "float16" if self.device in {"mps", "cuda"} else "float32"
        try:
            self.model.optimize_for_inference(compile=False, dtype=dtype, batch_size=1)
            self.optimized = True
        except Exception as exc:
            self.optimize_error = str(exc)

    @staticmethod
    def _extract_values(result: Any, name: str) -> Any:
        if hasattr(result, name):
            return getattr(result, name)
        if isinstance(result, dict):
            return result.get(name)
        return None

    @staticmethod
    def _as_numpy(values: Any) -> np.ndarray:
        if values is None:
            return np.asarray([])
        if hasattr(values, "detach"):
            values = values.detach().cpu().numpy()
        return np.asarray(values)

    def predict(
        self,
        frame: np.ndarray,
        confidence: float = 0.5,
        iou_threshold: float = 0.45,
    ) -> list[Detection]:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        predictions = self.model.predict(rgb, threshold=confidence)
        if isinstance(predictions, (list, tuple)) and predictions:
            predictions = predictions[0]

        boxes = self._as_numpy(self._extract_values(predictions, "xyxy"))
        scores = self._as_numpy(self._extract_values(predictions, "confidence"))
        class_ids = self._as_numpy(self._extract_values(predictions, "class_id"))
        if boxes.size == 0:
            return []
        if scores.size == 0:
            scores = np.ones((len(boxes),), dtype=np.float32)
        if class_ids.size == 0:
            class_ids = np.zeros((len(boxes),), dtype=np.int64)

        detections: list[Detection] = []
        class_counts: Counter[int] = Counter()
        label_counts: Counter[str] = Counter()
        for box, score, class_id_raw in zip(boxes, scores, class_ids):
            conf = float(score)
            if conf < confidence:
                continue
            class_id = int(class_id_raw)
            label = self._label_for_class_id(class_id)
            class_counts[class_id] += 1
            label_counts[label] += 1
            if label not in {"red", "blue"}:
                continue
            x1, y1, x2, y2 = [float(v) for v in box[:4]]
            detections.append(Detection(
                bbox=(x1, y1, x2, y2),
                confidence=conf,
                class_id=class_id,
                label=label,
            ))
        self.last_class_counts = dict(class_counts)
        self.last_label_counts = dict(label_counts)

        if detections and iou_threshold < 1.0:
            detections = OnnxModelAdapter._nms(detections, iou_threshold)
        return detections
