# Robocon 2027 – Distributed Gazebo / ROS 2 Lyrical launch

This splits the uploaded `competition.launch.py` into three launches:

- `arena.launch.py` – Machine 1: Gazebo world, Mustika, Earth Blocks, Sky Blocks, `/clock` bridge, competition manager and global TF utilities.
- `red_team.launch.py` – Machine 2: `robot_TR_red` and `robot_BR_red`.
- `blue_team.launch.py` – Machine 3: `robot_TR_blue` and `robot_BR_blue`.

The robot Xacro names, controller YAML names, spawn poses, controller list, sensor bridge topics, SLAM and Nav2 setup are retained from the uploaded launch file.

## Network assumptions

| Host | Ethernet IP | Ethernet interface |
|---|---:|---|
| Machine 1 (Gazebo) | `192.168.0.102` | `enp0s31f6` |
| Machine 2 (Red) | `192.168.0.100` | `enp3s0` |
| Machine 3 (Blue) | Use its actual Ethernet IP | Check with `ip -br addr` |

All machines must use the same ROS 2 domain and Cyclone DDS configuration, with Cyclone DDS bound to the local Ethernet interface. All three launch files set the same Gazebo Transport partition (`robocon2027`). `GZ_IP` is set to the Ethernet address supplied to the launch file so Gazebo Transport does not advertise the Wi-Fi address.

## Install

Copy the three `.launch.py` files into the package's `launch/` directory on all three computers:

```bash
mkdir -p ~/Downloads/robocon2027_competition_ws/src/robocon2027_competition_simulator/launch
# Copy arena.launch.py, red_team.launch.py and blue_team.launch.py into that directory.
```

Make sure the package installs its `launch/`, `worlds/`, `models/`, `urdf/` and `config/` directories in its `CMakeLists.txt` (or the equivalent setup for your package). Then build and source the workspace on each computer:

```bash
cd ~/Downloads/robocon2027_competition_ws
colcon build --symlink-install --packages-select robocon2027_competition_simulator
source /opt/ros/lyrical/setup.bash
source install/setup.bash
```

The package and required dependencies must be installed on each team computer too, because the team launch runs Xacro, `robot_state_publisher`, `ros_gz_sim create`, `ros_gz_bridge`, controller spawners, and optionally SLAM/Nav2 locally.

## Run order

### 1. Machine 1 – arena

```bash
source /opt/ros/lyrical/setup.bash
source ~/Downloads/robocon2027_competition_ws/install/setup.bash
ros2 launch robocon2027_competition_simulator arena.launch.py
```

Default `gz_ip` is `192.168.0.102` and default `gz_partition` is `robocon2027`.

### 2. Machine 2 – Red team

```bash
source /opt/ros/lyrical/setup.bash
source ~/Downloads/robocon2027_competition_ws/install/setup.bash
ros2 launch robocon2027_competition_simulator red_team.launch.py \
  gz_ip:=192.168.0.100 gz_partition:=robocon2027
```

### 3. Machine 3 – Blue team

First find the Blue PC Ethernet IP:

```bash
ip -br addr
```

Then pass the IP shown on its Ethernet interface (not its Wi-Fi interface):

```bash
source /opt/ros/lyrical/setup.bash
source ~/Downloads/robocon2027_competition_ws/install/setup.bash
ros2 launch robocon2027_competition_simulator blue_team.launch.py \
  gz_ip:=<BLUE_PC_ETHERNET_IP> gz_partition:=robocon2027
```

Start Machine 1 first and wait for Gazebo to finish loading the world. Then start Red and Blue team launches. Do not start another Gazebo instance on Machine 2 or Machine 3.

## Optional SLAM / Nav2

Both team launches default to SLAM and Nav2 disabled. To start SLAM:

```bash
ros2 launch robocon2027_competition_simulator red_team.launch.py \
  gz_ip:=192.168.0.100 start_slam:=true
```

To start SLAM and Nav2:

```bash
ros2 launch robocon2027_competition_simulator red_team.launch.py \
  gz_ip:=192.168.0.100 start_slam:=true start_navigation:=true
```

Use the equivalent command on Blue, replacing `gz_ip` with the Blue PC's Ethernet IP.

## Firewall note on Machine 1

Machine 1 has UFW active. Gazebo Transport uses UDP discovery ports (defaults `10317` and `10318`) and then establishes transport connections. For a trusted, isolated competition LAN, allow inbound traffic from each team PC on the Ethernet interface. Example for Red:

```bash
sudo ufw allow in on enp0s31f6 from 192.168.0.100
```

Add the corresponding rule for the Blue PC's actual Ethernet IP. This is host-restricted but permits all protocols from those trusted host IPs; use only on the trusted competition LAN. Keep the existing Cyclone DDS LAN rule as well. Do not open these rules on Wi-Fi.

## Important compatibility checks

1. `GZ_PARTITION` must match on all three machines.
2. Pass each machine's Ethernet IP as `gz_ip`; never pass its Wi-Fi IP.
3. The ROS 2 environment must already have `ROS_DOMAIN_ID=27`, `RMW_IMPLEMENTATION=rmw_cyclonedds_cpp`, `ROS_LOCALHOST_ONLY=0`, and the machine-specific `CYCLONEDDS_URI` set to its Ethernet interface.
4. `/clock` is bridged only on Machine 1. Team robot nodes use simulation time and receive that clock over ROS 2.
5. This launch split preserves the source spawn coordinates. In particular, the original file places both `robot_TR_*` and `robot_BR_*` at `y=-5.15`; verify this is intentional before competition.
6. The original global `tf_aggregator` parameters only define map anchors for `robot_BR_red` and `robot_BR_blue`. If the aggregator needs explicit anchors for the two `robot_TR_*` robots, update its node implementation/parameters separately.

## Source-level validation

The three generated Python launch files were syntax-checked with Python `ast.parse`. They still need runtime validation on the actual ROS 2 / Gazebo installation, including confirmation that the remote Gazebo Transport create service and each `gz_ros2_control` controller manager are reachable over LAN.
