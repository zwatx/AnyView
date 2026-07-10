from __future__ import annotations

import cv2
import numpy as np

# Both point sets are normalized 0..1 (image: fraction of frame, field: fraction
# of playing surface). Reprojection errors are reported in image pixels so they
# stay meaningful in the UI — `image_size` is the frame's pixel dimensions.

DEFAULT_IMAGE_SIZE = (1280.0, 720.0)


def _empty_fit() -> dict[str, object]:
    return {
        "homography": None,
        "rms_error": None,
        "point_errors": [],
        "projected_field_points": [],
    }


def fit_homography(
    image_points: list[list[float]],
    field_points: list[list[float]],
    image_size: list[float] | None = None,
) -> dict[str, object]:
    n = min(len(image_points), len(field_points))
    if n < 4:
        return _empty_fit()
    src = np.asarray(image_points[:n], dtype=np.float64).reshape(-1, 2)
    dst = np.asarray(field_points[:n], dtype=np.float64).reshape(-1, 2)
    try:
        matrix, _mask = cv2.findHomography(src, dst, 0)
    except cv2.error:
        return _empty_fit()
    if matrix is None or not np.all(np.isfinite(matrix)) or abs(np.linalg.det(matrix)) < 1e-12:
        return _empty_fit()

    projected = cv2.perspectiveTransform(src.reshape(-1, 1, 2), matrix).reshape(-1, 2)
    # Measure error in image space (field points pulled back through H⁻¹) so it
    # reads as pixels on the source frame.
    back = cv2.perspectiveTransform(dst.reshape(-1, 1, 2), np.linalg.inv(matrix)).reshape(-1, 2)
    size = image_size[:2] if image_size and len(image_size) >= 2 else DEFAULT_IMAGE_SIZE
    diff = (back - src) * np.asarray(size, dtype=np.float64)
    errors = np.linalg.norm(diff, axis=1)
    return {
        "homography": matrix.tolist(),
        "rms_error": float(np.sqrt(np.mean(errors**2))),
        "point_errors": [float(e) for e in errors],
        "projected_field_points": [[float(x), float(y)] for x, y in projected],
    }
