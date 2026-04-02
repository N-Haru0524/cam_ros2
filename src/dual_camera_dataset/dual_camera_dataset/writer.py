from __future__ import annotations

import csv
import queue
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2


@dataclass
class WriteJob:
    frame_index: int
    cam0_image: object
    cam1_image: object
    cam0_timestamp: float
    cam1_timestamp: float
    record_timestamp: float
    cam0_path: Path
    cam1_path: Path


class EpisodeWriter:
    def __init__(self, *, frames_csv_path: Path, max_queue_size: int, image_format: str = "png") -> None:
        self._frames_csv_path = frames_csv_path
        self._image_format = image_format
        self._jobs: queue.Queue[Optional[WriteJob]] = queue.Queue(maxsize=max_queue_size)
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._error: Optional[Exception] = None
        self._jobs_completed = 0

        self._csv_file = self._frames_csv_path.open("w", newline="", encoding="utf-8")
        self._csv_writer = csv.writer(self._csv_file)
        self._csv_writer.writerow(
            [
                "frame_index",
                "cam0_image",
                "cam1_image",
                "cam0_timestamp",
                "cam1_timestamp",
                "record_timestamp",
            ]
        )
        self._csv_file.flush()

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="episode_writer", daemon=True)
        self._thread.start()

    def submit(self, job: WriteJob) -> bool:
        self.raise_if_error()
        try:
            self._jobs.put_nowait(job)
            return True
        except queue.Full:
            return False

    def finish(self) -> None:
        if self._thread is None:
            self._csv_file.close()
            return
        self._jobs.put(None)
        self._thread.join(timeout=10.0)
        self._csv_file.flush()
        self._csv_file.close()
        self.raise_if_error()

    def raise_if_error(self) -> None:
        if self._error is not None:
            raise self._error

    @property
    def jobs_completed(self) -> int:
        return self._jobs_completed

    def _run(self) -> None:
        while not self._stop_event.is_set():
            job = self._jobs.get()
            if job is None:
                break
            try:
                self._write_image(job.cam0_path, job.cam0_image)
                self._write_image(job.cam1_path, job.cam1_image)
                self._csv_writer.writerow(
                    [
                        job.frame_index,
                        str(job.cam0_path.relative_to(job.cam0_path.parent.parent)),
                        str(job.cam1_path.relative_to(job.cam1_path.parent.parent)),
                        job.cam0_timestamp,
                        job.cam1_timestamp,
                        job.record_timestamp,
                    ]
                )
                self._csv_file.flush()
                self._jobs_completed += 1
            except Exception as exc:  # pragma: no cover
                self._error = exc
                break

    def _write_image(self, path: Path, image: object) -> None:
        ok = cv2.imwrite(str(path), image)
        if not ok:
            raise RuntimeError(f"Failed to write image to {path}")
