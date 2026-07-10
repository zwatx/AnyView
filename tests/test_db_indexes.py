from server.app.db import rows


def test_track_point_and_segment_queries_use_composite_indexes(temp_db):
    point_plan = rows(
        "EXPLAIN QUERY PLAN SELECT * FROM track_points WHERE track_id = ? ORDER BY frame_index",
        ("job_1",),
    )
    point_detail = " ".join(row["detail"] for row in point_plan)
    assert "idx_track_points_track_frame" in point_detail
    assert "USE TEMP B-TREE" not in point_detail

    segment_plan = rows(
        """
        EXPLAIN QUERY PLAN
        SELECT * FROM track_segments
        WHERE track_id = ? AND ? BETWEEN start_frame AND end_frame
        """,
        ("job_1", 10),
    )
    segment_detail = " ".join(row["detail"] for row in segment_plan)
    assert "idx_track_segments_track_frames" in segment_detail
