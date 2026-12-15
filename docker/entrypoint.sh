#!/usr/bin/env bash
set -e

USERNAME="dev"
USER_HOME="/home/${USERNAME}"
WS_DIR="${COLCON_WS:-${USER_HOME}/colcon_ws}"
BASHRC="${USER_HOME}/.bashrc"

# Optionally align container user UID/GID with host at runtime
if [ "$(id -u)" -eq 0 ]; then
    TARGET_UID="${HOST_UID:-$(id -u "${USERNAME}")}"
    TARGET_GID="${HOST_GID:-$(id -g "${USERNAME}")}"
    CURRENT_UID="$(id -u "${USERNAME}")"
    CURRENT_GID="$(id -g "${USERNAME}")"

    if [ "${TARGET_GID}" != "${CURRENT_GID}" ]; then
        if getent group "${TARGET_GID}" >/dev/null 2>&1; then
            EXISTING_GRP="$(getent group "${TARGET_GID}" | cut -d: -f1)"
            usermod -g "${EXISTING_GRP}" "${USERNAME}"
        else
            groupmod -g "${TARGET_GID}" "${USERNAME}"
        fi
    fi

    if [ "${TARGET_UID}" != "${CURRENT_UID}" ]; then
        usermod -u "${TARGET_UID}" "${USERNAME}"
    fi

    # Ensure home and native Docker build/install/log/ccache volumes are writable by 'dev'
    # Avoid recursive chown on ./src bind mount to keep macOS/Windows startup fast
    mkdir -p "${WS_DIR}/src" "${WS_DIR}/build" "${WS_DIR}/install" "${WS_DIR}/log" "${USER_HOME}/.ccache"
    chown "${TARGET_UID}:${TARGET_GID}" "${USER_HOME}" "${WS_DIR}" "${WS_DIR}/src"
    chown -R "${TARGET_UID}:${TARGET_GID}" "${WS_DIR}/build" "${WS_DIR}/install" "${WS_DIR}/log" "${USER_HOME}/.ccache"
    if [ -f "${USER_HOME}/.bashrc" ]; then
        chown "${TARGET_UID}:${TARGET_GID}" "${USER_HOME}/.bashrc"
    fi
fi

# Ensure ROS 2 Jazzy and colcon workspace are sourced in ~/.bashrc
touch "${BASHRC}"
if ! grep -q "# >>> ros2-devbox >>>" "${BASHRC}"; then
    cat <<'EOF' >> "${BASHRC}"

# >>> ros2-devbox >>>
if [ -f /opt/ros/jazzy/setup.bash ]; then
    source /opt/ros/jazzy/setup.bash
fi
if [ -f "${COLCON_WS:-/home/dev/colcon_ws}/install/setup.bash" ]; then
    source "${COLCON_WS:-/home/dev/colcon_ws}/install/setup.bash"
fi
export RMW_IMPLEMENTATION="${RMW_IMPLEMENTATION:-rmw_cyclonedds_cpp}"
export CYCLONEDDS_URI="${CYCLONEDDS_URI:-file:///etc/ros/cyclonedds.xml}"
# <<< ros2-devbox <<<
EOF
fi

if [ "$(id -u)" -eq 0 ]; then
    chown "$(id -u "${USERNAME}"):$(id -g "${USERNAME}")" "${BASHRC}"
fi

# Source ROS 2 environment for the foreground command
if [ -f /opt/ros/jazzy/setup.bash ]; then
    # shellcheck disable=SC1091
    source /opt/ros/jazzy/setup.bash
fi
if [ -f "${WS_DIR}/install/setup.bash" ]; then
    # shellcheck disable=SC1091
    source "${WS_DIR}/install/setup.bash"
fi

if [ "$#" -eq 0 ]; then
    set -- bash
fi

if [ "$(id -u)" -eq 0 ]; then
    export HOME="${USER_HOME}"
    export USER="${USERNAME}"
    exec gosu "${USERNAME}" "$@"
else
    exec "$@"
fi
