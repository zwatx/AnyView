import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app.execution import BoundedExecutor
from server.app import inference


def test_executor_enforces_capacity_and_cancels_queued_work():
    executor = BoundedExecutor(max_workers=1, max_queue=1, name="test-inference")
    started = threading.Event()
    release = threading.Event()
    ran_queued = threading.Event()

    def blocking():
        started.set()
        release.wait(timeout=2)

    assert executor.submit("running", blocking) is True
    assert started.wait(timeout=1)
    assert executor.submit("queued", ran_queued.set) is True
    assert executor.submit("rejected", lambda: None) is False
    assert executor.snapshot() == {
        "max_workers": 1,
        "max_queue": 1,
        "running": 1,
        "queued": 1,
        "available": 0,
    }

    assert executor.cancel("queued") is True
    release.set()
    deadline = time.monotonic() + 2
    while executor.state("running") is not None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert executor.state("running") is None
    assert ran_queued.is_set() is False


def test_model_adapter_is_reused_per_model_configuration(monkeypatch, tmp_path):
    created = []

    class DummyAdapter:
        def __init__(self, model_path, labels=None):
            created.append((model_path, labels))

    monkeypatch.setattr(inference, "OnnxModelAdapter", DummyAdapter)
    inference._MODEL_ADAPTERS.clear()
    model = tmp_path / "model.onnx"

    first = inference.get_model_adapter(model, ["blue", "red"])
    second = inference.get_model_adapter(model, ["blue", "red"])
    other = inference.get_model_adapter(model, ["robot"])

    assert first is second
    assert other is not first
    assert len(created) == 2


def test_executor_signals_running_work_to_cancel():
    executor = BoundedExecutor(max_workers=1, max_queue=0, name="test-cancel")
    started = threading.Event()
    observed = threading.Event()

    def running():
        started.set()
        while not executor.is_cancel_requested("running"):
            time.sleep(0.005)
        observed.set()

    assert executor.submit("running", running) is True
    assert started.wait(timeout=1)
    assert executor.request_cancel("running") is True
    assert observed.wait(timeout=1)
    executor.shutdown()
