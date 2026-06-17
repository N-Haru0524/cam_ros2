from __future__ import annotations

import json
import os
import time
from typing import Optional

import cv2
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import String
from std_srvs.srv import Trigger

from .camera import UsbCameraCapture
from .episode_manager import EpisodeManager
from .recorder import CameraSnapshot, EpisodeRecorder


class DualCameraRecorderNode(Node):
    def __init__(self) -> None:
        super().__init__("dual_camera_recorder")
        self._bridge = CvBridge()
        self._last_published_cam0_ts: Optional[float] = None
        self._last_published_cam1_ts: Optional[float] = None
        self._last_recorded_pair: Optional[tuple[float, float]] = None

        self.declare_parameter("camera0_device", 0)
        self.declare_parameter("camera1_device", 1)
        self.declare_parameter("camera0_frame_id", "camera0")
        self.declare_parameter("camera1_frame_id", "camera1")
        self.declare_parameter("camera_width", 640)
        self.declare_parameter("camera_height", 480)
        self.declare_parameter("camera_fps", 30.0)
        self.declare_parameter("publish_fps", 10.0)
        self.declare_parameter("dataset_root", "dataset")
        self.declare_parameter("writer_queue_size", 128)
        self.declare_parameter("reconnect_interval_sec", 1.0)
        self.declare_parameter("image_format", "png")
        self.declare_parameter("episode_notes", "")
        # Single-shot, index-named capture driven by the planner bridge. The
        # bridge confirms the robot is settled, then publishes one capture
        # request on capture_request_topic; we grab the latest frame pair, save
        # it as <index>_cam1/_cam2, and echo a capture_done message back so the
        # bridge can ack the planner. This is independent of the free-running
        # start/stop episode recording above.
        self.declare_parameter("capture_request_topic", "/one_planner_bridge/capture_request")
        self.declare_parameter("capture_done_topic", "/one_planner_bridge/capture_done")
        self.declare_parameter("capture_output_dir", "")

        width = int(self.get_parameter("camera_width").value)
        height = int(self.get_parameter("camera_height").value)
        fps = float(self.get_parameter("camera_fps").value)
        reconnect_interval_sec = float(self.get_parameter("reconnect_interval_sec").value)
        publish_fps = float(self.get_parameter("publish_fps").value)
        dataset_root = str(self.get_parameter("dataset_root").value)
        writer_queue_size = int(self.get_parameter("writer_queue_size").value)
        self._image_format = str(self.get_parameter("image_format").value)
        self._episode_notes = str(self.get_parameter("episode_notes").value)
        self._camera0_frame_id = str(self.get_parameter("camera0_frame_id").value)
        self._camera1_frame_id = str(self.get_parameter("camera1_frame_id").value)

        self._camera0 = UsbCameraCapture(
            device=self.get_parameter("camera0_device").value,
            width=width,
            height=height,
            fps=fps,
            reconnect_interval_sec=reconnect_interval_sec,
            name="camera0",
        )
        self._camera1 = UsbCameraCapture(
            device=self.get_parameter("camera1_device").value,
            width=width,
            height=height,
            fps=fps,
            reconnect_interval_sec=reconnect_interval_sec,
            name="camera1",
        )

        self._camera0_pub = self.create_publisher(Image, "/camera0/image_raw", qos_profile_sensor_data)
        self._camera1_pub = self.create_publisher(Image, "/camera1/image_raw", qos_profile_sensor_data)

        self._episode_manager = EpisodeManager(dataset_root)
        self._recorder = EpisodeRecorder(
            episode_manager=self._episode_manager,
            writer_queue_size=writer_queue_size,
            image_format=self._image_format,
        )

        self.create_service(Trigger, "/start_episode", self._handle_start_episode)
        self.create_service(Trigger, "/stop_episode", self._handle_stop_episode)

        capture_request_topic = str(self.get_parameter("capture_request_topic").value)
        capture_done_topic = str(self.get_parameter("capture_done_topic").value)
        self._capture_output_dir = str(self.get_parameter("capture_output_dir").value) \
            or os.path.join(dataset_root, "policy_captures")
        self._capture_done_pub = self.create_publisher(String, capture_done_topic, 10)
        self._capture_request_sub = self.create_subscription(
            String, capture_request_topic, self._on_capture_request, 10
        )

        timer_period = 1.0 / publish_fps if publish_fps > 0.0 else 0.1
        self._timer = self.create_timer(timer_period, self._on_timer)

        self._camera0.start()
        self._camera1.start()
        self.get_logger().info("dual_camera_recorder started")

    def destroy_node(self) -> bool:
        result = self._recorder.stop_episode()
        if result is not None:
            self._write_episode_metadata(result)
        self._camera0.stop()
        self._camera1.stop()
        return super().destroy_node()

    def _handle_start_episode(self, request: Trigger.Request, response: Trigger.Response) -> Trigger.Response:
        del request
        try:
            session = self._recorder.start_episode()
        except Exception as exc:
            response.success = False
            response.message = str(exc)
            return response

        self._last_recorded_pair = None
        response.success = True
        response.message = f"Started {session.episode_id}"
        self.get_logger().info(response.message)
        return response

    def _handle_stop_episode(self, request: Trigger.Request, response: Trigger.Response) -> Trigger.Response:
        del request
        result = self._recorder.stop_episode()
        if result is None:
            response.success = False
            response.message = "No active episode"
            return response

        self._write_episode_metadata(result)
        response.success = True
        response.message = (
            f"Stopped {result['session'].episode_id} with "
            f"{result['saved_frames']} saved frames and {result['dropped_frames']} dropped frames"
        )
        self.get_logger().info(response.message)
        return response

    def _on_timer(self) -> None:
        cam0 = self._camera0.get_latest_frame()
        cam1 = self._camera1.get_latest_frame()
        if cam0 is not None and cam0.capture_time != self._last_published_cam0_ts:
            self._camera0_pub.publish(self._to_image_msg(cam0.image, cam0.capture_time, self._camera0_frame_id))
            self._last_published_cam0_ts = cam0.capture_time
        if cam1 is not None and cam1.capture_time != self._last_published_cam1_ts:
            self._camera1_pub.publish(self._to_image_msg(cam1.image, cam1.capture_time, self._camera1_frame_id))
            self._last_published_cam1_ts = cam1.capture_time

        if not self._recorder.is_recording() or cam0 is None or cam1 is None:
            return

        current_pair = (cam0.capture_time, cam1.capture_time)
        if current_pair == self._last_recorded_pair:
            return

        record_time = time.time()
        accepted = self._recorder.submit_frame_pair(
            cam0=CameraSnapshot(image=cam0.image, capture_time=cam0.capture_time),
            cam1=CameraSnapshot(image=cam1.image, capture_time=cam1.capture_time),
            record_time=record_time,
        )
        if not accepted:
            self.get_logger().warning("Writer queue is full; dropping frame pair")
            return
        self._last_recorded_pair = current_pair

    def _on_capture_request(self, msg: String) -> None:
        try:
            req = json.loads(msg.data)
        except (ValueError, TypeError):
            self.get_logger().warning("capture_request: invalid JSON, ignoring")
            return
        index = req.get("sample_index", req.get("index"))
        if index is None:
            self.get_logger().warning("capture_request: missing index, ignoring")
            return
        out_dir = req.get("dir") or self._capture_output_dir
        self._do_indexed_capture(int(index), str(out_dir), req.get("tag"))

    def _do_indexed_capture(self, index: int, out_dir: str, tag: Optional[str]) -> None:
        """Save the latest frame pair as <index>_cam1/_cam2 and echo capture_done.

        camera0 -> _cam1, camera1 -> _cam2 (matches the one-side dataset naming).
        On any failure publishes ok=false so the planner can skip this index.
        """
        cam0 = self._camera0.get_latest_frame()
        cam1 = self._camera1.get_latest_frame()
        done = {
            "index": int(index),
            "tag": tag,
            "stamp_ns": self.get_clock().now().nanoseconds,
            "ok": False,
        }
        if cam0 is None or cam1 is None:
            done["error"] = "camera frame unavailable"
            self.get_logger().warning(f"capture[{index}]: frame unavailable")
            self._publish_capture_done(done)
            return
        try:
            os.makedirs(out_dir, exist_ok=True)
            ext = self._image_format
            cam1_path = os.path.join(out_dir, f"{index:06d}_cam1.{ext}")
            cam2_path = os.path.join(out_dir, f"{index:06d}_cam2.{ext}")
            if not cv2.imwrite(cam1_path, cam0.image):
                raise RuntimeError(f"cv2.imwrite failed: {cam1_path}")
            if not cv2.imwrite(cam2_path, cam1.image):
                raise RuntimeError(f"cv2.imwrite failed: {cam2_path}")
            done.update(
                ok=True,
                cam1_path=cam1_path,
                cam2_path=cam2_path,
                cam0_timestamp=cam0.capture_time,
                cam1_timestamp=cam1.capture_time,
            )
            self.get_logger().info(f"capture[{index}] -> {cam1_path}, {cam2_path}")
        except Exception as exc:  # noqa: BLE001 - report to planner, never crash node
            done["error"] = str(exc)
            self.get_logger().error(f"capture[{index}] failed: {exc}")
        self._publish_capture_done(done)

    def _publish_capture_done(self, done: dict) -> None:
        self._capture_done_pub.publish(String(data=json.dumps(done, separators=(",", ":"))))

    def _to_image_msg(self, frame: object, timestamp: float, frame_id: str) -> Image:
        image_msg = self._bridge.cv2_to_imgmsg(frame, encoding="bgr8")
        sec = int(timestamp)
        image_msg.header.stamp.sec = sec
        image_msg.header.stamp.nanosec = int((timestamp - sec) * 1_000_000_000)
        image_msg.header.frame_id = frame_id
        return image_msg

    def _write_episode_metadata(self, result: dict) -> None:
        session = result["session"]
        self._episode_manager.write_metadata(
            session=session,
            end_time=result["end_time"],
            camera0={
                "device": self._camera0.device,
                "width": self._camera0.width,
                "height": self._camera0.height,
                "fps": self._camera0.fps,
                "frame_id": self._camera0_frame_id,
            },
            camera1={
                "device": self._camera1.device,
                "width": self._camera1.width,
                "height": self._camera1.height,
                "fps": self._camera1.fps,
                "frame_id": self._camera1_frame_id,
            },
            image_format=self._image_format,
            dropped_frames={
                "writer_queue": result["dropped_frames"],
                "camera0_read_failures": self._camera0.read_failures,
                "camera1_read_failures": self._camera1.read_failures,
            },
            notes=self._episode_notes,
        )


def main(args: Optional[list[str]] = None) -> None:
    rclpy.init(args=args)
    node = DualCameraRecorderNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
