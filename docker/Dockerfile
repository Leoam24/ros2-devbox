# syntax=docker/dockerfile:1
FROM osrf/ros:jazzy-desktop-full

ARG DEBIAN_FRONTEND=noninteractive
ARG USERNAME=dev
ARG USER_UID=1000
ARG USER_GID=1000

# Install ROS 2 Jazzy robotics stack, Gazebo Harmonic bridge, MoveIt 2, CycloneDDS, and CLI tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    ros-jazzy-moveit \
    ros-jazzy-ros2-control \
    ros-jazzy-ros2-controllers \
    ros-jazzy-gz-ros2-control \
    ros-jazzy-ros-gz \
    ros-jazzy-rmw-cyclonedds-cpp \
    tmux \
    vim \
    git \
    curl \
    gosu \
    sudo \
    mesa-utils \
    libgl1 \
    python3-colcon-common-extensions \
    python3-vcstool \
    && rm -rf /var/lib/apt/lists/*

# Create non-root 'dev' user aligned with host UID/GID (handles Ubuntu 24.04 default 'ubuntu' UID 1000)
RUN existing_group="$(getent group "${USER_GID}" | cut -d: -f1 || true)" \
    && if [ -n "${existing_group}" ] && [ "${existing_group}" != "${USERNAME}" ]; then \
        groupmod -n "${USERNAME}" "${existing_group}"; \
    elif [ -z "${existing_group}" ]; then \
        groupadd --gid "${USER_GID}" "${USERNAME}"; \
    fi \
    && existing_user="$(getent passwd "${USER_UID}" | cut -d: -f1 || true)" \
    && if [ -n "${existing_user}" ] && [ "${existing_user}" != "${USERNAME}" ]; then \
        usermod -l "${USERNAME}" -d "/home/${USERNAME}" -m -g "${USER_GID}" "${existing_user}"; \
    elif [ -z "${existing_user}" ]; then \
        useradd --uid "${USER_UID}" --gid "${USER_GID}" -m -s /bin/bash "${USERNAME}"; \
    fi \
    && echo "${USERNAME} ALL=(ALL) NOPASSWD:ALL" > "/etc/sudoers.d/${USERNAME}" \
    && chmod 0440 "/etc/sudoers.d/${USERNAME}"

# Prepare workspace directories
RUN mkdir -p /home/${USERNAME}/colcon_ws/src \
             /home/${USERNAME}/colcon_ws/build \
             /home/${USERNAME}/colcon_ws/install \
             /home/${USERNAME}/colcon_ws/log \
             /etc/ros \
    && chown -R ${USER_UID}:${USER_GID} /home/${USERNAME}

# Default ROS 2 & DDS environment
ENV ROS_DISTRO=jazzy \
    RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
    CYCLONEDDS_URI=file:///etc/ros/cyclonedds.xml \
    COLCON_WS=/home/${USERNAME}/colcon_ws \
    TERM=xterm-256color

COPY config/cyclonedds.xml /etc/ros/cyclonedds.xml
COPY config/tmux.conf /home/${USERNAME}/.tmux.conf
COPY docker/entrypoint.sh /usr/local/bin/ros2-devbox-entrypoint.sh

RUN chown ${USER_UID}:${USER_GID} /home/${USERNAME}/.tmux.conf \
    && chmod +x /usr/local/bin/ros2-devbox-entrypoint.sh

WORKDIR /home/${USERNAME}/colcon_ws

ENTRYPOINT ["/usr/local/bin/ros2-devbox-entrypoint.sh"]
CMD ["sleep", "infinity"]
