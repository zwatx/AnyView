"""Fit a field camera from repeated, directly decoded WPILib AprilTags."""
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path

import cv2
import numpy as np

MIN_TAGS = 5
MIN_MARKED_TAGS = 3
TAG_SIZE_M = 0.1651
LAYOUT_DIR = Path(__file__).with_name("field_layouts")

# FIRST's common wide view with two end-camera insets beneath it. Only use
# this split if the fitted main field fits inside the upper view.
BROADCAST_MAIN = {"x1": 0., "y1": .10, "x2": 1., "y2": .67}
BROADCAST_INSETS = (
    {"x1": 0., "y1": .69, "x2": .49, "y2": .95},
    {"x1": .51, "y1": .69, "x2": 1., "y2": .95},
)


@lru_cache(maxsize=4)
def load_layout(year: int, field: str) -> tuple[dict[int, np.ndarray], tuple[float, float]]:
    if year not in (2025, 2026) or field not in ("welded", "andymark"):
        raise ValueError("AprilTag calibration supports the 2025 and 2026 FRC fields.")
    layout = json.loads((LAYOUT_DIR / f"{year}-{field}.json").read_text())
    half = TAG_SIZE_M / 2
    # NAPA corners follow the decoded artwork order. WPILib poses have +X
    # facing out of the tag, so the ordered corners lie in local Y and Z.
    local = np.array([[0, half, -half], [0, -half, -half], [0, -half, half], [0, half, half]])
    corners = {}
    for tag in layout["tags"]:
        pose = tag["pose"]
        w, x, y, z = (pose["rotation"]["quaternion"][axis] for axis in "WXYZ")
        rotation = np.array([
            [1 - 2*(y*y + z*z), 2*(x*y - z*w), 2*(x*z + y*w)],
            [2*(x*y + z*w), 1 - 2*(x*x + z*z), 2*(y*z - x*w)],
            [2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*(x*x + y*y)],
        ])
        corners[tag["ID"]] = local @ rotation.T + [pose["translation"][axis] for axis in "xyz"]
    return corners, (layout["field"]["length"], layout["field"]["width"])


def scan_tags(video: Path, time: float, section: dict | None, known: set[int], *, side_view=False):
    try:
        from napa_vision import NapaDetector
    except (ImportError, OSError) as error:
        raise RuntimeError("Install napa-vision 0.6.1 to detect AprilTags.") from error
    try:
        detector = NapaDetector(family="tag36h11", min_tag_px=16, recover_shadows=True, sharpening=0.8)
    except (RuntimeError, OSError, TypeError) as error:
        raise RuntimeError("NAPA could not start. Check the napa-vision 0.6.1 installation.") from error

    cap = cv2.VideoCapture(str(video))
    samples = defaultdict(list)
    distant_frames = []
    width = height = 0
    read_frames = set()
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not np.isfinite(fps) or fps <= 0:
            raise ValueError("The source video could not be read.")
        offsets = (-0.6, -0.3, 0, 0.3, 0.6)
        if side_view:
            # Robots can hide the distant tag on an inset for several seconds.
            offsets += (-12, -9, -6, -3, 3, 6, 9, 12)
        for offset in offsets:
            index = max(0, round((time + offset)*fps))
            if index in read_frames:
                continue
            cap.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, frame = cap.read()
            if not ok:
                continue
            read_frames.add(index)
            height, width = frame.shape[:2]
            x1, y1, x2, y2 = (0, 0, width, height)
            if section:
                x1, y1, x2, y2 = (round(section[k]*n) for k, n in zip(
                    ("x1", "y1", "x2", "y2"), (width, height, width, height), strict=True,
                ))
            gray = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
            frame_tags = defaultdict(list)
            for tag in detector.detect(gray):
                if tag.hamming == 0 and tag.tag_id in known:
                    frame_tags[tag.tag_id].append(tag.corners + [x1, y1])
            unique = {tag_id: sightings[0] for tag_id, sightings in frame_tags.items() if len(sightings) == 1}
            if abs(offset) > 1:
                distant_frames.append(unique)
            else:
                for tag_id, corners in unique.items():
                    samples[tag_id].append(corners)
    finally:
        cap.release()
    if not read_frames:
        raise ValueError("No video frame was available at the selected time.")

    nearby = _stable_anchors(samples)
    for frame_tags in distant_frames:
        # A long seek must still show the selected view. Shared tag corners
        # provide a check against cuts and cameras that have panned.
        shared = [tag for tag in frame_tags if tag in nearby]
        if len(shared) >= 2 and all(
            np.max(np.linalg.norm(frame_tags[tag] - nearby[tag], axis=1)) <= 4 for tag in shared
        ):
            for tag_id, corners in frame_tags.items():
                samples[tag_id].append(corners)
    return _stable_anchors(samples), (width, height), sorted(samples)


def _stable_anchors(samples):
    anchors = {}
    for tag_id, points in samples.items():
        center = np.median(points, axis=0)
        # Duplicate IDs from picture-in-picture were removed per frame. A
        # moving view or a cut can still make a tag's corners inconsistent.
        if len(points) >= 2 and np.max(np.linalg.norm(points - center, axis=2)) <= 4:
            anchors[tag_id] = center
    return anchors


def _field_fits_section(fit, section):
    grid = np.array([(x, y) for x in np.linspace(0, 1, 41) for y in np.linspace(0, 1, 13)])
    flat = cv2.perspectiveTransform(grid.reshape(-1, 1, 2), np.linalg.inv(fit["bumper_matrix"])).reshape(-1, 2)
    camera = np.asarray(fit["camera_matrix"])
    rays = (flat - camera[:2, 2]) / np.diag(camera)[:2]
    r2 = np.sum(rays * rays, axis=1)
    k1, k2 = fit["distortion"][:2]
    pixels = camera[:2, 2] + rays * (1 + k1*r2 + k2*r2*r2)[:, None] * np.diag(camera)[:2]
    left, top, right, bottom = (section[k] for k in ("x1", "y1", "x2", "y2"))
    # Some broadcast cameras crop the near field corners horizontally and
    # the bottom rail vertically. Check the visible body of the field.
    visible = pixels[(pixels[:, 0] > left + .015) & (pixels[:, 0] < right - .015), 1]
    return bool(visible.size and np.mean((visible >= top - .02) & (visible <= bottom + .02)) >= .95)


def calibrate_recording(video: Path, year: int, start: float, end: float, ensure_active):
    """Find a stable, recording-specific map and any independently fitted insets."""
    if year not in (2025, 2026):
        raise ValueError("AprilTag calibration supports the 2025 and 2026 FRC fields.")
    span = end - start
    if span < 4:
        raise ValueError("The recording is too short to verify a stable field camera.")
    layouts = {name: load_layout(year, name) for name in ("welded", "andymark")}
    times = [start + min(limit, span * share) for limit, share in ((6, .25), (29, .55), (75, .8))]
    known = set().union(*(layout for layout, _ in layouts.values()))

    def view(section, *, layout_names, side_view=False):
        scans = []
        for time in times:
            ensure_active()
            try:
                anchors, size, _ = scan_tags(video, time, section, known, side_view=side_view)
            except (ValueError, cv2.error):
                continue
            for earlier, earlier_size in scans:
                shared = sorted(earlier.keys() & anchors.keys())
                if len(shared) < 3 or size != earlier_size:
                    continue
                # A second timestamp rules out a transient camera or cut.
                if any(np.max(np.linalg.norm(anchors[key] - earlier[key], axis=1)) > max(2, size[0] / 480)
                       for key in shared):
                    continue
                combined = {**earlier, **anchors}
                candidates = []
                for name in layout_names:
                    layout, dimensions = layouts[name]
                    usable = {key: points for key, points in combined.items() if key in layout}
                    try:
                        fit = fit_camera(usable, layout, dimensions, size, section, side_view=side_view)
                    except ValueError:
                        continue
                    if section and not side_view and not _field_fits_section(fit, section):
                        continue
                    candidates.append({"field": name, "fit": fit, "section": section, "tags": sorted(usable)})
                if candidates:
                    return min(candidates, key=lambda candidate: candidate["fit"]["rms_error"])
            if anchors:
                scans.append((anchors, size))
        return None

    main = view(BROADCAST_MAIN, layout_names=layouts) or view(None, layout_names=layouts)
    if main is None:
        raise ValueError("The recording did not show enough stable field AprilTags.")
    sides = []
    if main["section"]:
        for index, section in enumerate(BROADCAST_INSETS, start=1):
            side = view(section, layout_names=(main["field"],), side_view=True)
            if side:
                sides.append({**side, "id": f"auto-side-{index}"})
    return {"season": year, "main": main, "sides": sides}


def fit_camera(anchors, layout, field_size, image_size, section=None, *, side_view=False, marked_centers=None):
    """Estimate lens and pose; return two normalized image-to-field mappings."""
    length, width = field_size
    obj = np.array([layout[k] for k in anchors], dtype=np.float32)
    img = np.array(list(anchors.values()), dtype=np.float32)
    if marked_centers:
        if not side_view or not section:
            raise ValueError("Marked tag centers require a side-camera field area.")
        # The decoded tags can share the hub. Widely spaced marks supply
        # the independent leverage needed by the lower end-camera view.
        if len(anchors) < 4:
            raise ValueError("Need at least four stable decoded tags before adding marked centers.")
        return _fit_marked_side(obj, img, marked_centers, layout, field_size, image_size, section)
    # Multiple tags on one wall cannot constrain the rest of the field.
    if len(obj) < MIN_TAGS:
        raise ValueError(f"Need at least {MIN_TAGS} stable decoded tags in this camera view.")
    spread_x, spread_y, spread_z = np.ptp(obj.mean(axis=1), axis=0)
    clustered = spread_x < length * 0.25 or spread_y < width * 0.12
    # An end camera can see several faces of one hub and a separate trench.
    # Hub tags alone cannot tell focal length and radial distortion apart.
    can_fit_end = (side_view and spread_x >= length * 0.025
                   and spread_y >= width * 0.25 and spread_z >= 0.15)
    if not clustered:
        try:
            return _fit_camera(obj, img, field_size, image_size, section, side_view=side_view, end_view=False)
        except ValueError:
            if not can_fit_end:
                raise
    elif not can_fit_end:
        raise ValueError("Decoded tags are clustered. Choose a wider view of the field.")
    return _fit_camera(obj, img, field_size, image_size, section, side_view=True, end_view=True)


def _fit_marked_side(obj, img, marks, layout, field_size, image_size, section):
    if len(marks) < MIN_MARKED_TAGS:
        raise ValueError(f"Mark at least {MIN_MARKED_TAGS} additional tags across the side view.")
    centers = np.array([layout[tag].mean(axis=0) for tag in marks], dtype=np.float32)
    pixels = np.array(list(marks.values()), dtype=np.float32)
    span_x, span_y, _ = np.ptp(centers, axis=0)
    panel_width = (section["x2"] - section["x1"]) * image_size[0]
    if (span_x < .20 * field_size[0] or span_y < .25 * field_size[1]
            or np.ptp(pixels[:, 0]) < .30 * panel_width):
        raise ValueError("Mark tags on separate structures and spread across the side view.")

    # Select the lens using withheld static landmarks. A small error on the
    # decoded hub corners alone says little about an inset's edges.
    best = None
    for floating_center, second_radial in ((False, False), (True, False), (False, True), (True, True)):
        options = dict(side_view=True, end_view=True, marked=True, floating_center=floating_center,
                       second_radial=second_radial)
        try:
            fit = _fit_camera(
                np.vstack((obj.reshape(-1, 3), centers)), np.vstack((img.reshape(-1, 2), pixels)),
                field_size, image_size, section, **options,
            )
            errors = []
            for idx in range(len(centers)):
                mask = np.arange(len(centers)) != idx
                holdout = _fit_camera(
                    np.vstack((obj.reshape(-1, 3), centers[mask])),
                    np.vstack((img.reshape(-1, 2), pixels[mask])),
                    field_size, image_size, section, **options,
                    probe=(centers[idx], pixels[idx]),
                )
                errors.append(holdout["probe_error"])
        except ValueError:
            continue
        if max(errors) > max(3.5, .0054 * panel_width):
            continue
        error = float(np.mean(errors))
        if best is None or error < best["held_out_tag_error_px"] - .1:
            best = fit | {"held_out_tag_error_px": error}
    if best is None:
        raise ValueError("The marked tags did not predict each other's positions. Check their IDs and centers.")
    # A marked fit observes the main structures and the distant end of
    # the panel independently. Limit extrapolation to the last anchor.
    left, right = best["field_x_range"]
    observed = 1 - np.concatenate((obj.reshape(-1, 3), centers))[:, 0] / field_size[0]
    best["field_x_range"] = [float(max(0, min(left, observed.min() - .02))),
                             float(min(1, max(right, observed.max() + .02)))]
    return best


def _fit_camera(obj, img, field_size, image_size, section, *, side_view, end_view,
                marked=False, floating_center=False, second_radial=False, probe=None):
    full_w, full_h = image_size
    length, width = field_size
    origin_x = origin_y = 0
    w, h = full_w, full_h
    bottom = section["y2"] if section else 1
    if side_view:
        if not section:
            raise ValueError("Draw a field area for this side camera.")
        origin_x, origin_y, right, lower = (
            round(section[k] * size) for k, size in zip(
                ("x1", "y1", "x2", "y2"), (full_w, full_h, full_w, full_h), strict=True,
            )
        )
        w, h = right - origin_x, lower - origin_y
        if w <= 0 or h <= 0:
            raise ValueError("The side camera field area is too small.")
        img = img - np.array([origin_x, origin_y], dtype=np.float32)
        bottom = 1
    camera = np.array([[w*0.75, 0, w/2], [0, w*0.75, bottom*h/2], [0, 0, 1.0]])
    flags = cv2.CALIB_USE_INTRINSIC_GUESS | cv2.CALIB_FIX_ASPECT_RATIO | cv2.CALIB_ZERO_TANGENT_DIST | cv2.CALIB_FIX_K3
    if end_view and not floating_center:
        flags |= cv2.CALIB_FIX_PRINCIPAL_POINT
    if end_view and not second_radial:
        flags |= cv2.CALIB_FIX_K2
    try:
        rms, camera, dist, rotations, translations = cv2.calibrateCamera(
            [obj.reshape(-1, 3)], [img.reshape(-1, 2)], (w, h), camera, None, flags=flags,
            criteria=(cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 100, 1e-9),
        )
        rotation = cv2.Rodrigues(rotations[0])[0]
        translation = translations[0].ravel()
        center = -rotation.T @ translation
        local = np.diag([1/w, 1/h, 1]) @ camera
        coefficients = dist.ravel()
        if (not np.isfinite(rms) or rms > max(2.0, w*0.0018)
                or not 0.25 <= local[0, 0] <= 3.0
                or not 0.25 <= local[0, 2] <= 0.75
                or not 0.05 <= local[1, 2] <= 0.85
                or not (0.30 if end_view else 0.7) <= center[2] <= 20
                or not np.all(np.isfinite(coefficients))):
            raise ValueError("This tag fit did not produce a reliable camera pose.")
        k1, k2 = coefficients[:2]
        coverage = None
        if end_view:
            # A wide extrapolation can have a tiny corner residual. Require
            # this to be a low end camera and only use its half of the field.
            if not (-3 <= center[0] <= length + 3 and -3 <= center[1] <= width + 3
                    and center[2] <= 2 and rms <= (max(.8, .00128 * w) if marked else .6)
                    and np.all((obj @ rotation.T + translation)[..., 2] > 0)
                    and min(abs(center[0]), abs(center[0] - length)) <= 2):
                raise ValueError("The close-up tag fit did not produce a reliable end-camera pose.")
            coverage = [0.5, 1.0] if center[0] < length / 2 else [0.0, 0.5]
            if marked:
                corners = np.array([(x, y) for x in (0, w) for y in (0, h)])
                maximum = np.linalg.norm((corners - camera[:2, 2]) / np.diag(camera)[:2], axis=1).max()
                radii = np.linspace(0, maximum * 3, 256)
                r2 = radii ** 2
                distorted = radii * (1 + k1*r2 + k2*r2*r2)
                reaches = np.flatnonzero(distorted >= maximum)
                if not len(reaches) or np.any(1 + 3*k1*r2[:reaches[0]+1] + 5*k2*r2[:reaches[0]+1]**2 <= .15):
                    raise ValueError("The fitted lens is unstable at the edge of the inset.")
            elif k1 < 0:
                # For a one-coefficient lens, the inverse must stay on the
                # monotonic branch throughout the rectangular inset.
                r = np.sqrt(0.85 / (-3 * k1))
                corner_radius = np.hypot(w / (2 * camera[0, 0]), h / (2 * camera[1, 1]))
                if corner_radius >= r * (1 + k1 * r * r):
                    raise ValueError("The fitted lens is unstable at the edge of the inset.")
        else:
            # Wide fits describe the whole playing surface.
            grid = np.array([(x, y, 0) for x in np.linspace(0, length, 5)
                             for y in np.linspace(0, width, 5)])
            view = grid @ rotation.T + translation
            if np.any(view[:, 2] <= 0):
                raise ValueError("The fitted camera does not cover the field plane.")
            r2 = np.linspace(0, np.max(np.sum((view[:, :2]/view[:, 2:])**2, axis=1)), 32)
            if np.any(1 + 3*k1*r2 + 5*k2*r2*r2 <= 0.15):
                raise ValueError("The fitted lens is unstable near the edge of the field.")

        # WPILib +X points toward the red end; AnyView displays that end at x=0.
        field_normalizer = np.array([[-1/length, 0, 1], [0, 1/width, 0], [0, 0, 1]])
        # Persist the lens in normalized full-video coordinates, as used by
        # replay boxes and by the detector after it offsets each crop.
        panel_to_frame = np.array([[1, 0, origin_x], [0, 1, origin_y], [0, 0, 1]])
        normalized = np.diag([1/full_w, 1/full_h, 1]) @ panel_to_frame @ camera

        def plane(z):
            projection = normalized @ np.column_stack((rotation[:, :2], translation + z*rotation[:, 2]))
            return (field_normalizer @ np.linalg.inv(projection)).tolist()

        result = {"matrix": plane(0), "bumper_matrix": plane(0.1),
                  "camera_matrix": normalized.tolist(), "distortion": coefficients.tolist(),
                  "rms_error": float(rms), **({"field_x_range": coverage} if coverage else {})}
        if probe is not None:
            target, click = probe
            projected, _ = cv2.projectPoints(target.reshape(1, 3), rotations[0], translation, camera, dist)
            if (target @ rotation.T + translation)[2] <= 0:
                raise ValueError("A marked tag fell behind the camera.")
            result["probe_error"] = float(np.linalg.norm(projected.ravel() + [origin_x, origin_y] - click))
        return result
    except (cv2.error, np.linalg.LinAlgError) as error:
        raise ValueError("Could not fit a camera from the decoded tags.") from error
