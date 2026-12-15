# `ros2-devbox`

[![CI](https://github.com/Leoam24/ros2-devbox/actions/workflows/ci.yml/badge.svg)](https://github.com/Leoam24/ros2-devbox/actions/workflows/ci.yml)
[![ROS 2 Jazzy](https://img.shields.io/badge/ROS%202-Jazzy-22314E?logo=ros&logoColor=white)](https://docs.ros.org/en/jazzy/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)

Environnement de développement robotique portable et reproductible basé sur **ROS 2 Jazzy**, **Gazebo Harmonic**, **MoveIt 2**, **`ros2_control`** et **CycloneDDS**, prêt à l'emploi sur **macOS (Apple Silicon / Intel)**, **Windows 11 (WSL2 / WSLg)** et **Ubuntu 24.04**, piloté par un CLI Python sans dépendance externe (`devbox.py`).

## Architecture

```mermaid
flowchart LR
    Host["Hôte (macOS / WSL2 / Ubuntu)"] -->|"devbox.py (détection OS, GUI, réseau)"| Compose["docker compose + override"]
    Host -->|"Bind mount ./src"| WS["/home/dev/colcon_ws/src"]
    Compose --> Container["Conteneur ros2-devbox (ROS 2 Jazzy)"]
    Container --> WS
    Container --> Vol["Volumes Docker natifs: build / install / log"]
    Container --> Tmux["Session tmux: Build | Simulation Gazebo | Nodes ROS 2"]
```

### Pourquoi cette architecture ?

- **Compilation rapide sur macOS & Windows** : `./src` reste monté depuis l'hôte (édition directe dans VS Code / Cursor), tandis que `build/`, `install/` et `log/` résident dans des volumes Docker natifs (`colcon_build`, `colcon_install`, `colcon_log`) pour éviter la lenteur des entrées/sorties disque hôte ↔ conteneur.
- **Zéro conflit de permissions** : `docker/entrypoint.sh` aligne l'UID/GID de l'utilisateur `dev` sur celui de votre session hôte et source automatiquement `/opt/ros/jazzy/setup.bash` et `/home/dev/colcon_ws/install/setup.bash`.
- **DDS fiable** : `RMW_IMPLEMENTATION=rmw_cyclonedds_cpp` avec [config/cyclonedds.xml](config/cyclonedds.xml) préconfiguré.

---

## Démarrage rapide

```bash
git clone git@github.com:Leoam24/ros2-devbox.git
cd ros2-devbox
./devbox.py up --build
./devbox.py shell
```

> **Astuce** : ajoutez un alias pour appeler `devbox` depuis n'importe quel dossier :
> ```bash
> alias devbox="python3 $(pwd)/devbox.py"
> ```

---

## Commandes du CLI (`devbox.py`)

| Commande | Action |
| --- | --- |
| `./devbox.py up [--build] [--no-gui]` | Détecte l'OS, génère `.devbox/compose.override.yml`, construit l'image si besoin et démarre le conteneur en arrière-plan. |
| `./devbox.py shell [--no-tmux]` | Ouvre une session `tmux` à 3 panneaux (**Build**, **Simulation Gazebo**, **Nodes ROS 2**). |
| `./devbox.py build [args...]` | Exécute `colcon build --symlink-install` dans `/home/dev/colcon_ws` (transmet aussi vos flags, ex. `--packages-select my_pkg`). |
| `./devbox.py clean [-y]` | Supprime les volumes `build/`, `install/` et `log/` pour repartir sur une compilation propre (ne touche jamais à `./src`). |
| `./devbox.py down` | Arrête proprement le conteneur tout en conservant le cache de compilation dans les volumes Docker. |

---

## Support multi-OS & rendu graphique (Gazebo / RViz2)

| OS hôte | Réseau | Affichage GUI | Prérequis |
| --- | --- | --- | --- |
| **Ubuntu / Linux** | `--network host` | `/tmp/.X11-unix` + `/dev/dri` + `xhost +local:docker` | Docker Engine + Compose v2, serveur X11 (`xhost`) |
| **macOS (M3 / Intel)** | Bridge + `host.docker.internal` + ports DDS `7400-7419/udp` | `DISPLAY=host.docker.internal:0` + `LIBGL_ALWAYS_SOFTWARE=1` | Docker Desktop + [XQuartz](https://www.xquartz.org/) (`brew install --cask xquartz`) avec *Autoriser les clients réseau* activé |
| **Windows 11 (WSL2)** | `--network host` | Montage natif `/mnt/wslg` (Wayland + X11) + `/dev/dxg` | Docker Desktop (backend WSL2) ; exécuter `devbox.py` depuis Ubuntu WSL2 |

Pour un usage terminal uniquement (sans serveur X), passez `--no-gui` à `up` ou `shell`.

---

## VS Code / Cursor Dev Containers

Ce dépôt inclut [.devcontainer/devcontainer.json](.devcontainer/devcontainer.json) :

1. Ouvrez le dossier `ros2-devbox` dans VS Code ou Cursor.
2. Lancez **Dev Containers: Reopen in Container**.
3. Travaillez directement dans `/home/dev/colcon_ws` en tant que `dev` avec les extensions ROS 2, C++, Python, CMake et YAML préconfigurées.

---

## Structure du dépôt

```text
ros2-devbox/
├── .devcontainer/
│   └── devcontainer.json       # Configuration VS Code / Cursor Dev Containers
├── .github/workflows/
│   └── ci.yml                  # CI GitHub Actions (tests unitaires, syntaxe, build Docker)
├── config/
│   ├── cyclonedds.xml          # Configuration CycloneDDS
│   └── tmux.conf               # Thème et raccourcis tmux multi-panneaux
├── docker/
│   ├── Dockerfile              # Image ROS 2 Jazzy + MoveIt 2 + ros2_control + Gazebo bridge
│   └── entrypoint.sh           # Sourcing ROS 2 + alignement UID/GID
├── src/                        # Packages ROS 2 montés depuis l'hôte
├── tests/
│   └── test_devbox.py          # Tests unitaires de devbox.py
├── .dockerignore
├── .gitignore
├── devbox.py                   # CLI orchestrateur cross-platform (stdlib Python)
├── docker-compose.yml          # Service, montage ./src et volumes natifs
├── LICENSE
└── README.md
```

---

## Note sur l'architecture Docker (`amd64` / `arm64`)

L'image officielle `osrf/ros:jazzy-desktop-full` est publiée sur Docker Hub en `linux/amd64` (elle s'exécute via Rosetta sur Apple Silicon). Si vous souhaitez construire une image **100 % native `linux/arm64` + `linux/amd64`**, remplacez la base dans [docker/Dockerfile](docker/Dockerfile) par `ros:jazzy-ros-base` (image officielle multi-architecture) et installez `ros-jazzy-desktop-full` dans la couche `apt-get`.

---

## Tests locaux

```bash
python3 -m unittest discover -s tests -v
bash -n docker/entrypoint.sh
docker compose config -q
```

## Licence

Distribué sous licence MIT — voir [LICENSE](LICENSE).
