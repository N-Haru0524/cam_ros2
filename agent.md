# Research-Oriented Dual USB Camera Dataset Recorder

## Goal

Create a ROS2 Humble container dedicated only to:
- capturing two USB RGB cameras
- publishing image topics
- recording dataset episodes on demand

This container must not include robot control, planning, or learning code.

## Core behavior

- Always capture from two USB cameras in background threads
- Always publish:
  - /camera0/image_raw
  - /camera1/image_raw
- Keep latest frames in memory
- When recording is OFF:
  - publish only
  - do not save
- When recording is ON:
  - save frames continuously as an episode

## Recording control

Provide ROS2 services:
- /start_episode
- /stop_episode

Each recording session creates a new episode directory.

## Dataset structure

dataset/
  episode_000001/
    cam0/
      000000.png
      000001.png
    cam1/
      000000.png
      000001.png
    frames.csv
    episode_meta.yaml

## frames.csv columns

- frame_index
- cam0_image
- cam1_image
- cam0_timestamp
- cam1_timestamp
- record_timestamp

## episode_meta.yaml contents

- episode_id
- start_time
- end_time
- duration_sec
- camera0 device / width / height / fps / frame_id
- camera1 device / width / height / fps / frame_id
- image_format
- dropped frame counts
- optional notes

## Required implementation constraints

- Use Python + rclpy
- Use OpenCV VideoCapture
- Use separate capture threads for camera0 and camera1
- Use queue or buffered writer to avoid blocking capture
- Save PNG images by default
- Record timestamps for every saved frame
- Implement reconnect retry if camera read fails
- Keep code modular:
  - node.py
  - camera.py
  - recorder.py
  - episode_manager.py
  - writer.py

## Non-goals for now

Do not implement yet:
- robot state recording
- rosbag
- camera_info
- hardware sync
- compression
- calibration pipeline
