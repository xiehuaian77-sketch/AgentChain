import threading


class TaskCancellationRegistry:
    """Thread-safe cooperative cancellation registry for active Agent tasks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, threading.Event] = {}

    def register(self, task_id: str) -> threading.Event:
        with self._lock:
            ev = threading.Event()
            self._events[task_id] = ev
            return ev

    def cancel(self, task_id: str) -> bool:
        with self._lock:
            ev = self._events.get(task_id)
            if ev is not None:
                ev.set()
                return True
            return False

    def is_cancelled(self, task_id: str) -> bool:
        with self._lock:
            ev = self._events.get(task_id)
            return bool(ev and ev.is_set())

    def unregister(self, task_id: str) -> None:
        with self._lock:
            self._events.pop(task_id, None)


cancellation_registry = TaskCancellationRegistry()
