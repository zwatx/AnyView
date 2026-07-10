from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from threading import BoundedSemaphore, Lock
from typing import Any, Callable


class BoundedExecutor:
    """A small observable executor with hard admission and queued cancellation."""

    def __init__(self, max_workers: int, max_queue: int, name: str = "inference") -> None:
        if max_workers < 1 or max_queue < 0:
            raise ValueError("max_workers must be positive and max_queue non-negative")
        self.max_workers = max_workers
        self.max_queue = max_queue
        self._slots = BoundedSemaphore(max_workers + max_queue)
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix=name)
        self._lock = Lock()
        self._futures: dict[str, Future] = {}
        self._running: set[str] = set()
        self._cancel_requested: set[str] = set()

    def submit_future(
        self, job_id: str, fn: Callable[..., Any], *args, **kwargs
    ) -> Future | None:
        if not self._slots.acquire(blocking=False):
            return None
        with self._lock:
            if job_id in self._futures:
                self._slots.release()
                return None

        def run():
            with self._lock:
                self._running.add(job_id)
            try:
                return fn(*args, **kwargs)
            finally:
                with self._lock:
                    self._running.discard(job_id)

        try:
            future = self._executor.submit(run)
        except BaseException:
            self._slots.release()
            raise
        with self._lock:
            self._futures[job_id] = future

        def release(done: Future) -> None:
            with self._lock:
                if self._futures.get(job_id) is done:
                    self._futures.pop(job_id, None)
                self._running.discard(job_id)
                self._cancel_requested.discard(job_id)
            self._slots.release()

        future.add_done_callback(release)
        return future

    def submit(self, job_id: str, fn: Callable[..., Any], *args, **kwargs) -> bool:
        return self.submit_future(job_id, fn, *args, **kwargs) is not None

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            future = self._futures.get(job_id)
        return bool(future and future.cancel())

    def request_cancel(self, job_id: str) -> bool:
        """Cancel queued work or signal cooperative cancellation to running work."""
        with self._lock:
            future = self._futures.get(job_id)
            if future is None or future.done():
                return False
            running = job_id in self._running
            if running:
                self._cancel_requested.add(job_id)
        return True if running else future.cancel()

    def is_cancel_requested(self, job_id: str) -> bool:
        with self._lock:
            return job_id in self._cancel_requested

    def shutdown(self, wait: bool = True) -> None:
        with self._lock:
            queued = [job_id for job_id in self._futures if job_id not in self._running]
            running = list(self._running)
            self._cancel_requested.update(running)
        for job_id in queued:
            self.cancel(job_id)
        self._executor.shutdown(wait=wait, cancel_futures=True)

    def state(self, job_id: str) -> str | None:
        with self._lock:
            future = self._futures.get(job_id)
            if future is None or future.done():
                return None
            return "running" if job_id in self._running else "queued"

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            active = sum(1 for future in self._futures.values() if not future.done())
            running = len(self._running)
        capacity = self.max_workers + self.max_queue
        return {
            "max_workers": self.max_workers,
            "max_queue": self.max_queue,
            "running": running,
            "queued": max(0, active - running),
            "available": max(0, capacity - active),
        }


# Local video inference is intentionally conservative: ONNX already uses its
# own CPU thread pool, so multiple Python jobs mostly multiply memory pressure.
inference_executor = BoundedExecutor(max_workers=1, max_queue=3)
