from __future__ import annotations

from pathlib import Path


class Settings:
    app_name: str = "FRC Strategy Scout"
    base_dir: Path = Path(__file__).resolve().parent.parent.parent
    data_dir: Path = base_dir / "data"
    upload_dir: Path = data_dir / "uploads"
    work_dir: Path = data_dir / "work"
    output_dir: Path = data_dir / "outputs"
    db_path: Path = data_dir / "app.sqlite3"
    model_path: Path = base_dir / "server" / "best.onnx"
    tba_base_url: str = "https://www.thebluealliance.com/api/v3"


settings = Settings()
