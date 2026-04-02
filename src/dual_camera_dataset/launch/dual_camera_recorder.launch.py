from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description() -> LaunchDescription:
    return LaunchDescription(
        [
            Node(
                package="dual_camera_dataset",
                executable="dual_camera_recorder",
                name="dual_camera_recorder",
                output="screen",
            )
        ]
    )
