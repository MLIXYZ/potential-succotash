import time
from contextlib import contextmanager


def elapsed_ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


class Timings:
    def __init__(self) -> None:
        self.start = time.perf_counter()
        self.stages: list[dict] = []

    def add(self, label: str, kind: str, ms: int) -> None:
        self.stages.append({"label": label, "kind": kind, "ms": ms})

    @contextmanager
    def stage(self, label: str, kind: str):
        start = time.perf_counter()
        try:
            yield
        finally:
            self.add(label, kind, elapsed_ms(start))

    def report(self) -> dict:
        return {"total_ms": elapsed_ms(self.start), "stages": self.stages}
