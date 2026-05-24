#!/usr/bin/env python3
"""Auto-label sampled frame images with a local RF-DETR checkpoint.

The output uses YOLO detection labels:
    class_id x_center y_center width height

By default class 0 is red and class 1 is blue, matching the local RF-DETR
adapter used by the app.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import cv2

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from server.app.model_adapter import RFDetrModelAdapter


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
DEFAULT_MODEL_PATH = REPO_ROOT / "server" / "rfdetr-large.pth"
CLASS_TO_ID = {"red": 0, "blue": 1}


def iter_images(path: Path) -> list[Path]:
    if path.is_file():
        return [path] if path.suffix.lower() in IMAGE_EXTENSIONS else []
    return sorted(
        file
        for file in path.rglob("*")
        if file.is_file() and file.suffix.lower() in IMAGE_EXTENSIONS
    )


def yolo_line(
    bbox: tuple[float, float, float, float],
    label: str,
    image_width: int,
    image_height: int,
) -> str | None:
    class_id = CLASS_TO_ID.get(label)
    if class_id is None or image_width <= 0 or image_height <= 0:
        return None

    x1, y1, x2, y2 = bbox
    x1 = max(0.0, min(float(image_width), x1))
    y1 = max(0.0, min(float(image_height), y1))
    x2 = max(0.0, min(float(image_width), x2))
    y2 = max(0.0, min(float(image_height), y2))
    box_width = max(0.0, x2 - x1)
    box_height = max(0.0, y2 - y1)
    if box_width <= 1 or box_height <= 1:
        return None

    x_center = (x1 + x2) / 2 / image_width
    y_center = (y1 + y2) / 2 / image_height
    width = box_width / image_width
    height = box_height / image_height
    return f"{class_id} {x_center:.6f} {y_center:.6f} {width:.6f} {height:.6f}"


def write_data_yaml(output_dir: Path) -> None:
    (output_dir / "data.yaml").write_text(
        "\n".join(
            [
                "path: .",
                "train: images/train",
                "val: images/train",
                "test: images/train",
                "names:",
                "  0: red",
                "  1: blue",
                "",
            ]
        )
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Auto-label images with local RF-DETR large and write YOLO labels."
    )
    parser.add_argument(
        "--images",
        type=Path,
        required=True,
        help="Image file or directory of sampled frame images.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Output dataset directory.",
    )
    parser.add_argument(
        "--model-path",
        type=Path,
        default=DEFAULT_MODEL_PATH,
        help="RF-DETR checkpoint path. Defaults to server/rfdetr-large.pth.",
    )
    parser.add_argument("--confidence", type=float, default=0.5)
    parser.add_argument("--iou-threshold", type=float, default=0.45)
    parser.add_argument(
        "--copy-images",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Copy images into output-dir/images/train.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    model_path = args.model_path.expanduser().resolve()
    if not model_path.exists():
        raise SystemExit(f"RF-DETR checkpoint not found: {model_path}")

    image_paths = iter_images(args.images.expanduser())
    if not image_paths:
        raise SystemExit(f"No images found under {args.images}")

    output_dir = args.output_dir.expanduser()
    images_dir = output_dir / "images" / "train"
    labels_dir = output_dir / "labels" / "train"
    images_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)
    write_data_yaml(output_dir)

    print(f"Loading RF-DETR large checkpoint: {model_path}")
    adapter = RFDetrModelAdapter(model_path, labels=["red", "blue"], variant="large")
    print(f"Model ready on {adapter.device}; optimized={adapter.optimized}")

    labeled_images = 0
    total_detections = 0
    for index, image_path in enumerate(image_paths, start=1):
        frame = cv2.imread(str(image_path))
        if frame is None:
            print(f"Skipping unreadable image: {image_path}")
            continue

        height, width = frame.shape[:2]
        detections = adapter.predict(
            frame,
            confidence=args.confidence,
            iou_threshold=args.iou_threshold,
        )
        lines = [
            line
            for detection in detections
            if (
                line := yolo_line(
                    detection.bbox,
                    detection.label,
                    width,
                    height,
                )
            )
        ]

        output_image_path = images_dir / image_path.name
        if args.copy_images:
            shutil.copy2(image_path, output_image_path)
        else:
            output_image_path = image_path

        label_path = labels_dir / f"{image_path.stem}.txt"
        label_path.write_text("\n".join(lines) + ("\n" if lines else ""))
        labeled_images += 1
        total_detections += len(lines)
        print(f"{index}/{len(image_paths)} {output_image_path.name}: {len(lines)} labels")

    print(f"Wrote {labeled_images} images and {total_detections} labels to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
