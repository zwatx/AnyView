from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

# Both point sets are normalized 0..1 (image: fraction of frame, field: fraction
# of playing surface). Reprojection errors are reported in image pixels so they
# stay meaningful in the UI — `image_size` is the frame's pixel dimensions.

DEFAULT_IMAGE_SIZE = (1280.0, 720.0)


@dataclass(frozen=True)
class CameraLens:
    camera_matrix: np.ndarray
    distortion: np.ndarray
    bumper_matrix: np.ndarray

    @classmethod
    def from_metadata(cls, data: object) -> CameraLens | None:
        if not isinstance(data, dict) or "camera_matrix" not in data:
            return None
        try:
            camera, distortion, bumper = (
                np.asarray(data[key], dtype=np.float64)
                for key in ("camera_matrix", "distortion", "bumper_matrix")
            )
        except (KeyError, ValueError, TypeError):
            return None
        if (camera.shape != (3, 3) or bumper.shape != (3, 3) or distortion.shape != (5,)
                or camera[0, 0] <= 0 or camera[1, 1] <= 0
                or not all(np.isfinite(array).all() for array in (camera, distortion, bumper))):
            return None
        return cls(camera, distortion, bumper)

    def correct(self, point: np.ndarray) -> np.ndarray:
        return cv2.undistortPointsIter(
            point, self.camera_matrix, self.distortion, None, self.camera_matrix,
            (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 20, 1e-8),
        )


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
