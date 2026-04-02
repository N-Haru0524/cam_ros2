FROM osrf/ros:humble-desktop

ENV DEBIAN_FRONTEND=noninteractive
ENV ROS_WS=/workspace

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3-colcon-common-extensions \
    ros-humble-cv-bridge \
    ros-humble-rqt-image-view \
    python3-opencv \
    python3-yaml \
    v4l-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR ${ROS_WS}

COPY src ${ROS_WS}/src

RUN /bin/bash -lc "source /opt/ros/humble/setup.bash && colcon build --symlink-install"

CMD ["/bin/bash", "-lc", "source /opt/ros/humble/setup.bash && source /workspace/install/setup.bash && ros2 run dual_camera_dataset dual_camera_recorder"]
