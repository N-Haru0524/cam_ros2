from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml


def utc_iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


@dataclass
class EpisodePaths:
    root: Path
    cam0_dir: Path
    cam1_dir: Path
    frames_csv: Path
    meta_yaml: Path


@dataclass
class EpisodeSession:
    episode_id: str
    index: int
    start_time: float
    paths: EpisodePaths


class EpisodeManager:
    def __init__(self, dataset_root: str) -> None:
        self._dataset_root = Path(dataset_root)
        self._dataset_root.mkdir(parents=True, exist_ok=True)

    def start_new_episode(self) -> EpisodeSession:
        next_index = self._find_next_index()
        episode_id = f"episode_{next_index:06d}"
        root = self._dataset_root / episode_id
        cam0_dir = root / "cam0"
        cam1_dir = root / "cam1"
        frames_csv = root / "frames.csv"
        meta_yaml = root / "episode_meta.yaml"

        cam0_dir.mkdir(parents=True, exist_ok=False)
        cam1_dir.mkdir(parents=True, exist_ok=False)

        session = EpisodeSession(
            episode_id=episode_id,
            index=next_index,
            start_time=datetime.now(tz=timezone.utc).timestamp(),
            paths=EpisodePaths(
                root=root,
                cam0_dir=cam0_dir,
                cam1_dir=cam1_dir,
                frames_csv=frames_csv,
                meta_yaml=meta_yaml,
            ),
        )
        return session

    def write_metadata(
        self,
        *,
        session: EpisodeSession,
        end_time: float,
        camera0: dict,
        camera1: dict,
        image_format: str,
        dropped_frames: dict,
        notes: str,
    ) -> None:
        payload = {
            "episode_id": session.episode_id,
            "start_time": utc_iso(session.start_time),
            "end_time": utc_iso(end_time),
            "duration_sec": max(0.0, end_time - session.start_time),
            "camera0": camera0,
            "camera1": camera1,
            "image_format": image_format,
            "dropped_frame_counts": dropped_frames,
            "notes": notes or None,
        }
        with session.paths.meta_yaml.open("w", encoding="utf-8") as stream:
            yaml.safe_dump(payload, stream, sort_keys=False)

    def _find_next_index(self) -> int:
        max_index: Optional[int] = None
        for path in self._dataset_root.glob("episode_*"):
            suffix = path.name.removeprefix("episode_")
            if suffix.isdigit():
                current = int(suffix)
                max_index = current if max_index is None else max(max_index, current)
        return 1 if max_index is None else max_index + 1
