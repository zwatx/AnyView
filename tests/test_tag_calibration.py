from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest

from server.app.config import settings
from server.app.db import loads, one, tx, utcnow
from server.app.homography import CameraLens
from server.app.inference import DetectionPipeline, SideView, load_camera_setup, load_side_views
from server.app.main import app
from server.app.model_adapter import BumperOnnxModelAdapter, Detection
from server.app import tag_calibration
from server.app.tag_calibration import fit_camera, load_layout, scan_tags


def fixture_camera():
    layout, size = load_layout(2026, "welded")
    center = np.array([8.35, -5.1, 3.3])
    forward = np.array([8.3, 4.0, 0]) - center
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0, 0, 1])
    right /= np.linalg.norm(right)
    rotation = np.array([right, np.cross(forward, right), forward])
    camera = np.array([[970.0, 0, 960], [0, 970, 365], [0, 0, 1]])
    dist = np.array([-0.37, 0.27, 0, 0, 0])
    rvec = cv2.Rodrigues(rotation)[0]
    tvec = -rotation @ center

    def project(points):
        return cv2.projectPoints(np.array(points, dtype=float), rvec, tvec, camera, dist)[0].reshape(-1, 2)

    return layout, size, {i: project(layout[i]) for i in (5, 6, 8, 17, 18, 27)}, project


def test_automatic_calibration_requires_repeatable_anchors(monkeypatch):
    _, _, tags, _ = fixture_camera()

    def scan(_video, _time, _section, _known, *, side_view=False):
        return ({} if side_view else tags), (1920, 1080), sorted(tags)

    monkeypatch.setattr(tag_calibration, "scan_tags", scan)
    got = tag_calibration.calibrate_recording(Path("recording.mp4"), 2026, 6, 169, lambda: None)
    assert got["main"]["tags"] == sorted(tags)
    assert got["main"]["fit"]["rms_error"] < .01
    assert got["sides"] == []

    def moving(_video, time, _section, _known, **_options):
        return {i: corners + [time, 0] for i, corners in tags.items()}, (1920, 1080), sorted(tags)

    monkeypatch.setattr(tag_calibration, "scan_tags", moving)
    with pytest.raises(ValueError, match="enough stable"):
        tag_calibration.calibrate_recording(Path("recording.mp4"), 2026, 6, 169, lambda: None)


def test_tag_fit_projects_held_out_bumper_positions():
    layout, size, tags, project = fixture_camera()
    fit = fit_camera(tags, layout, size, (1920, 1080), {"y2": 0.65})
    lens = CameraLens.from_metadata(fit)
    assert lens is not None
    xyz = np.array([[1.5, 1.8, 0.1], [8.1, 3.9, 0.1], [14.2, 6.9, 0.1]])
    image = (project(xyz) / [1920, 1080]).reshape(-1, 1, 2)
    field = cv2.perspectiveTransform(lens.correct(image), lens.bumper_matrix).reshape(-1, 2)
    np.testing.assert_allclose(field, np.column_stack((1 - xyz[:, 0] / size[0], xyz[:, 1] / size[1])), atol=0.002)
    with pytest.raises(ValueError, match="at least 5"):
        fit_camera(dict(list(tags.items())[:4]), layout, size, (1920, 1080))


def test_close_up_fit_is_accurate_on_its_end_and_rejects_the_opposite_end():
    layout, size = load_layout(2026, "welded")
    shape = np.array([1920, 1080])
    section = {"x1": .51, "y1": .69, "x2": 1., "y2": .95}
    center = np.array([16.1, -.38, .64])
    forward = np.array([11.9, 2.5, .75]) - center
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0, 0, 1])
    right /= np.linalg.norm(right)
    rotation = np.array([right, np.cross(forward, right), forward])
    camera = np.array([[765, 0, .755*shape[0]], [0, 765, .82*shape[1]], [0, 0, 1]])
    distortion = np.array([-.31, 0, 0, 0, 0])

    def project(xyz):
        return cv2.projectPoints(
            np.asarray(xyz, dtype=float), cv2.Rodrigues(rotation)[0], -rotation @ center, camera, distortion,
        )[0].reshape(-1, 2)

    tags = {tag: project(layout[tag]) for tag in (5, 7, 8, 9, 10)}
    fit = fit_camera(tags, layout, size, shape, section, side_view=True)
    assert fit["field_x_range"] == [0., .5]
    wider_tags = tags | {tag: project(layout[tag]) for tag in (17, 18)}
    assert fit_camera(wider_tags, layout, size, shape, section, side_view=True)["field_x_range"] == [0., .5]
    with pytest.raises(ValueError, match="clustered"):
        fit_camera(tags, layout, size, shape, section)

    side = SideView("right", np.array(fit["matrix"]), tuple(section.values()),
                    CameraLens.from_metadata(fit), tuple(fit["field_x_range"]))
    adapter = BumperOnnxModelAdapter.__new__(BumperOnnxModelAdapter)
    pipeline = DetectionPipeline(adapter, side_views=(side,))
    for xyz in ([13.1, 3.2, .1], [10.7, 2.4, .1], [6.7, 3.9, .1]):
        (x, y), = project([xyz])
        det = Detection((x-10, y-5, x+10, y+5), .9, 1, "red")
        expected_x = 1 - xyz[0] / size[0]
        assert pipeline._project(det, *shape, side) == (expected_x <= .5)
        if expected_x <= .5:
            np.testing.assert_allclose((det.field_x, det.field_y), (expected_x, xyz[1]/size[1]), atol=.002)
        else:
            assert det.field_x is None


def test_side_fit_uses_distant_marked_centers_and_rejects_a_misidentified_mark():
    layout, size = load_layout(2026, "welded")
    shape = np.array([1920, 1080])
    section = {"x1": .51, "y1": .69, "x2": 1., "y2": .95}
    center = np.array([16.1, -.31, .65])
    forward = np.array([11.9, 3.0, .85]) - center
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0, 0, 1])
    right /= np.linalg.norm(right)
    rotation = np.array([right, np.cross(forward, right), forward])
    camera = np.array([[700., 0, 1410], [0, 700., 898], [0, 0, 1.]])
    distortion = np.array([-.36, .14, 0, 0, 0])

    def project(xyz):
        return cv2.projectPoints(
            np.asarray(xyz, dtype=float), cv2.Rodrigues(rotation)[0], -rotation @ center, camera, distortion,
        )[0].reshape(-1, 2)

    tags = {tag: project(layout[tag]) for tag in (5, 8, 9, 10)}
    marks = {tag: project([layout[tag].mean(axis=0)])[0] for tag in (12, 19, 20, 22)}
    fit = fit_camera(tags, layout, size, shape, section, side_view=True, marked_centers=marks)
    assert fit["held_out_tag_error_px"] < .1
    assert fit["field_x_range"][1] > .65
    lens = CameraLens.from_metadata(fit)
    assert lens is not None
    probes = np.array([[13.6, 5.2, .1], [11.7, 6.1, .1], [6.2, 3.6, .1]])
    image = (project(probes) / shape).reshape(-1, 1, 2)
    projected = cv2.perspectiveTransform(lens.correct(image), lens.bumper_matrix).reshape(-1, 2)
    np.testing.assert_allclose(projected, np.column_stack((1 - probes[:, 0]/size[0], probes[:, 1]/size[1])), atol=.002)
    with pytest.raises(ValueError, match="Check their IDs and centers"):
        fit_camera(tags, layout, size, shape, section, side_view=True,
                   marked_centers=marks | {22: marks[22] + [32, 15]})
    with pytest.raises(ValueError, match="side-camera field area"):
        fit_camera(tags, layout, size, shape, section, marked_centers=marks)


def test_side_scan_recovers_remote_tags_only_for_the_selected_camera(monkeypatch):
    class Capture:
        def isOpened(self):
            return True

        def get(self, key):
            return 10

        def set(self, key, value):
            self.index = value

        def read(self):
            return True, np.full((100, 100, 3), self.index, dtype=np.uint8)

        def release(self):
            pass

    def detect(image):
        frame = image[0, 0]
        tags = (5, 7) if frame <= 90 else (8, 9) if frame <= 126 else (8, 9, 10)
        return [
            SimpleNamespace(hamming=0, tag_id=tag, corners=np.array([[0, 0], [0, 4], [4, 4], [4, 0]])+tag)
            for tag in tags
        ]

    monkeypatch.setattr("server.app.tag_calibration.cv2.VideoCapture", lambda _: Capture())
    monkeypatch.setattr("napa_vision.NapaDetector", lambda **_: SimpleNamespace(detect=detect))
    known = {5, 7, 8, 9, 10}
    close, _, _ = scan_tags(Path("fake.mp4"), 12, None, known)
    side, size, decoded = scan_tags(Path("fake.mp4"), 12, None, known, side_view=True)
    assert set(close) == {8, 9}
    assert set(side) == set(decoded) == {8, 9, 10}
    assert size == (100, 100)


def test_preview_and_save_tag_calibration_leave_the_manual_record_intact(temp_db, tmp_path, monkeypatch):
    _, _, tags, _ = fixture_camera()
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    source = uploads / "camera.mp4"
    source.touch()
    monkeypatch.setattr(settings, "upload_dir", uploads)
    monkeypatch.setattr("server.app.main.scan_tags", lambda *args, **kw: (tags, (1920, 1080), sorted(tags)))
    now = utcnow()
    with tx() as conn:
        conn.execute(
            "INSERT INTO calibrations (calibration_id, camera_label, homography_json, created_at, updated_at)"
            " VALUES ('manual','Saved',?,?,?)",
            ('[[1,0,0],[0,1,0],[0,0,1]]', now, now),
        )
        conn.execute(
            "INSERT INTO inference_jobs (job_id,event_key,status,source_ref,params_json,updated_at)"
            " VALUES ('clip','2026hop','complete',?,'{\"calibration_id\":\"manual\"}',?)",
            (str(Path(source).resolve()), now),
        )
    client = TestClient(app)
    body = {"job_id": "clip", "frame_time": 12.5}
    preview = client.post("/api/calibrations/tags", json=body)
    assert preview.json()["available"]
    assert len(preview.json()["tags"]) == 6
    assert "calibration_id" not in preview.json()
    saved = client.post("/api/calibrations/tags", json={**body, "save": True})
    assert saved.status_code == 200
    cal_id = saved.json()["calibration_id"]
    assert cal_id != "manual"
    assert load_camera_setup(cal_id)[2] is not None
    homography, _, legacy_lens = load_camera_setup("manual")
    assert legacy_lens is None
    np.testing.assert_allclose(homography, np.eye(3))
    assert loads(one("SELECT homography_json FROM calibrations WHERE calibration_id = ?", (cal_id,))["homography_json"])["tag_fit"]["ids"] == sorted(tags)

    revised = client.post("/api/calibrations/tags", json={
        **body, "calibration_id": cal_id, "event_key": "2026cur", "section_of_interest": None,
        "camera_label": "Corrected", "save": True,
    })
    assert revised.json()["calibration_id"] == cal_id
    assert one("SELECT event_key,section_of_interest_json FROM calibrations WHERE calibration_id = ?", (cal_id,)) == {
        "event_key": "2026cur", "section_of_interest_json": None,
    }
    monkeypatch.setattr("server.app.main.scan_tags", lambda *args, **kw: ({}, (1920, 1080), []))
    assert client.post("/api/calibrations/tags", json={**body, "save": True}).status_code == 422
    assert one("SELECT COUNT(*) AS n FROM calibrations")["n"] == 2


def test_side_camera_requires_its_own_crop_and_cannot_overlap_the_main_view(temp_db, tmp_path, monkeypatch):
    _, field_size, tags, project = fixture_camera()
    side_scale, side_origin = .4, np.array([1152, 540])
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    source = upload_dir / "recording.mp4"
    source.touch()
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    stamp = utcnow()
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs(job_id,event_key,status,source_type,source_ref,updated_at) "
            "VALUES ('clip','2026hop','complete','upload',?,?)", (str(source), stamp),
        )
    main_section = {"x1": 0, "y1": 0, "x2": 1, "y2": .5}
    side_section = {"x1": .6, "y1": .5, "x2": 1, "y2": 1}

    def scan(_source, _time, section, _ids, *, side_view):
        assert section == side_section
        assert side_view
        return {tag: corners * side_scale + side_origin for tag, corners in tags.items()}, (1920, 1080), sorted(tags)

    monkeypatch.setattr("server.app.main.scan_tags", scan)
    with closing(TestClient(app)) as client:
        points = [[.1, .1], [.3, .1], [.1, .3], [.3, .3]]
        main = client.post("/api/calibrations", json={
            "event_key": "2026hop", "camera_label": "Main", "image_points": points,
            "field_points": points, "section_of_interest": main_section,
        }).json()["calibration_id"]
        body = {"job_id": "clip", "frame_time": 12.5, "camera_role": "side", "save": True}
        assert client.post("/api/calibrations/tags", json=body).status_code == 422
        invalid_mark = client.post("/api/calibrations/tags", json=body | {
            "section_of_interest": side_section, "tag_centers": {12: [.2, .8]},
        })
        assert invalid_mark.status_code == 422
        assert "outside the side-camera field area" in invalid_mark.json()["detail"]
        response = client.post("/api/calibrations/tags", json={**body, "section_of_interest": side_section})
        assert response.status_code == 200, response.text
        side = response.json()["calibration_id"]
        lens = load_side_views(main, [side])[0].lens
        assert lens is not None
        assert lens.camera_matrix[0, 2] > .75  # A right inset has an off-centre full-frame principal point.
        xyz = np.array([[8.1, 3.9, 0.1], [14.2, 6.9, 0.1]])
        image = ((project(xyz) * side_scale + side_origin) / [1920, 1080]).reshape(-1, 1, 2)
        field = cv2.perspectiveTransform(lens.correct(image), lens.bumper_matrix).reshape(-1, 2)
        np.testing.assert_allclose(field, np.column_stack((1 - xyz[:, 0] / field_size[0], xyz[:, 1] / field_size[1])), atol=0.002)
        assert loads(one("SELECT homography_json FROM calibrations WHERE calibration_id = ?", (side,))["homography_json"])["camera_role"] == "side"

        duplicate = client.post("/api/jobs", json={
            "upload_path": str(source), "calibration_id": main, "side_calibration_ids": [side, side],
        })
        assert duplicate.status_code == 422
        wrong_role = client.post("/api/jobs", json={
            "upload_path": str(source), "calibration_id": side, "side_calibration_ids": [main],
        })
        assert wrong_role.status_code == 422
        assert "main-view" in wrong_role.json()["detail"]
        with tx() as conn:
            conn.execute("UPDATE calibrations SET section_of_interest_json = ? WHERE calibration_id = ?", ('{"x1":0,"y1":0,"x2":1,"y2":0.5}', side))
        response = client.post("/api/jobs", json={
            "upload_path": str(source), "calibration_id": main, "side_calibration_ids": [side],
        })
        assert response.status_code == 422
        assert "overlap" in response.json()["detail"]
