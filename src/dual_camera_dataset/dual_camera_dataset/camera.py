from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional

import cv2


@dataclass(frozen=True)
class CameraFrame:
    image: object
    capture_time: float


class UsbCameraCapture:
    def __init__(
        self,
        *,
        device: int | str,
        width: int,
        height: int,
        fps: float,
        reconnect_interval_sec: float,
        name: str,
    ) -> None:
        self._device = device
        self._width = width
        self._height = height
        self._fps = fps
        self._reconnect_interval_sec = reconnect_interval_sec
        self._name = name

        self._capture: Optional[cv2.VideoCapture] = None
        self._frame_lock = threading.Lock()
        self._latest_frame: Optional[CameraFrame] = None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._frame_counter = 0
        self._read_failures = 0
        self._reconnect_count = 0

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name=f"{self._name}_capture", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._release_capture()

    def get_latest_frame(self) -> Optional[CameraFrame]:
        with self._frame_lock:
            return self._latest_frame

    @property
    def frame_counter(self) -> int:
        return self._frame_counter

    @property
    def read_failures(self) -> int:
        return self._read_failures

    @property
    def reconnect_count(self) -> int:
        return self._reconnect_count

    @property
    def width(self) -> int:
        return self._width

    @property
    def height(self) -> int:
        return self._height

    @property
    def fps(self) -> float:
        return self._fps

    @property
    def device(self) -> int | str:
        return self._device

    def _run(self) -> None:
        while not self._stop_event.is_set():
            if not self._ensure_capture():
                time.sleep(self._reconnect_interval_sec)
                continue

            ok, frame = self._capture.read()
            now = time.time()
            if not ok or frame is None:
                self._read_failures += 1
                self._release_capture()
                time.sleep(self._reconnect_interval_sec)
                continue

            with self._frame_lock:
                self._latest_frame = CameraFrame(image=frame, capture_time=now)
            self._frame_counter += 1

            # Yield the GIL so the rclpy spin thread can run its publish timer;
            # without this the tight read loops of both cameras starve it.
            time.sleep(0.005)

    def _ensure_capture(self) -> bool:
        if self._capture is not None and self._capture.isOpened():
            return True

        self._capture = cv2.VideoCapture(self._device, cv2.CAP_V4L2)
        if not self._capture.isOpened():
            self._release_capture()
            self._reconnect_count += 1
            return False

        # Force the V4L2 backend (not GStreamer, which intermittently fails the
        # second stream and triggers reconnects) and uncompressed YUYV. YUYV
        # avoids the per-frame JPEG decode that would hold the GIL and starve the
        # publish timer; two 640x480 streams fit USB2 bandwidth at 30 fps.
        self._capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUYV"))
        self._capture.set(cv2.CAP_PROP_FRAME_WIDTH, float(self._width))
        self._capture.set(cv2.CAP_PROP_FRAME_HEIGHT, float(self._height))
        self._capture.set(cv2.CAP_PROP_FPS, float(self._fps))
        return True

    def _release_capture(self) -> None:
        if self._capture is not None:
            self._capture.release()
        self._capture = None
