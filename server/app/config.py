from __future__ import annotations

from pathlib import Path
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


class Settings:
    app_name: str = "FRC Strategy Scout"
    base_dir: Path = Path(__file__).resolve().parent.parent.parent
    data_dir: Path = base_dir / "data"
    upload_dir: Path = data_dir / "uploads"
    work_dir: Path = data_dir / "work"
    output_dir: Path = data_dir / "outputs"
    db_path: Path = data_dir / "app.sqlite3"
    model_path: Path = base_dir / "server" / "best.onnx"
    bumper_model_path: Path = data_dir / "models" / "team2102-bumpers.onnx"
    offpalette_model_path: Path = data_dir / "models" / "team2102-offpalette.onnx"
    bumper_digit_model_path: Path = data_dir / "models" / "team2102-digits.onnx"
    rfdetr_small_path: Path = base_dir / "server" / "rfdetr-small.pth"
    rfdetr_large_path: Path = base_dir / "server" / "rfdetr-large.pth"
    roboflow_workspace: str = os.getenv("ROBOFLOW_WORKSPACE", "zawatx")
    roboflow_model_id: str = os.getenv("ROBOFLOW_MODEL_ID", "vigil-dataset-26s5n/7")
    tba_base_url: str = "https://www.thebluealliance.com/api/v3"


settings = Settings()
