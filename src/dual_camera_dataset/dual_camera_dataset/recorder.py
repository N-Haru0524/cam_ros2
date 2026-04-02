from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional

from .episode_manager import EpisodeManager, EpisodeSession
from .writer import EpisodeWriter, WriteJob


@dataclass
class CameraSnapshot:
    image: object
    capture_time: float


@dataclass
class ActiveEpisode:
    session: EpisodeSession
    writer: EpisodeWriter
    frame_index: int = 0
    dropped_frames: int = 0


class EpisodeRecorder:
    def __init__(
        self,
        *,
        episode_manager: EpisodeManager,
        writer_queue_size: int,
        image_format: str,
    ) -> None:
        self._episode_manager = episode_manager
        self._writer_queue_size = writer_queue_size
        self._image_format = image_format
        self._lock = threading.Lock()
        self._active: Optional[ActiveEpisode] = None

    def is_recording(self) -> bool:
        with self._lock:
            return self._active is not None

    def start_episode(self) -> EpisodeSession:
        with self._lock:
            if self._active is not None:
                raise RuntimeError("Episode is already recording")
            session = self._episode_manager.start_new_episode()
            writer = EpisodeWriter(
                frames_csv_path=session.paths.frames_csv,
                max_queue_size=self._writer_queue_size,
                image_format=self._image_format,
            )
            writer.start()
            self._active = ActiveEpisode(session=session, writer=writer)
            return session

    def stop_episode(self) -> Optional[dict]:
        with self._lock:
            active = self._active
            self._active = None
        if active is None:
            return None
        active.writer.finish()
        end_time = time.time()
        return {
            "session": active.session,
            "end_time": end_time,
            "saved_frames": active.writer.jobs_completed,
            "dropped_frames": active.dropped_frames,
        }

    def submit_frame_pair(self, *, cam0: CameraSnapshot, cam1: CameraSnapshot, record_time: float) -> bool:
        with self._lock:
            active = self._active
            if active is None:
                return False
            frame_index = active.frame_index
            active.frame_index += 1
            ext = self._image_format
            job = WriteJob(
                frame_index=frame_index,
                cam0_image=cam0.image.copy(),
                cam1_image=cam1.image.copy(),
                cam0_timestamp=cam0.capture_time,
                cam1_timestamp=cam1.capture_time,
                record_timestamp=record_time,
                cam0_path=active.session.paths.cam0_dir / f"{frame_index:06d}.{ext}",
                cam1_path=active.session.paths.cam1_dir / f"{frame_index:06d}.{ext}",
            )
            accepted = active.writer.submit(job)
            if not accepted:
                active.dropped_frames += 1
            return accepted
