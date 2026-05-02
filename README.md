# PX4 Autostart — ROS 2 Humble + Gazebo SITL

Autostart script for PX4 SITL + Gazebo Classic + MAVROS on Ubuntu 22.04.

## What it does
- Launches Gazebo + PX4 SITL (iris model, empty world)
- Starts MAVROS bridge
- Streams offboard setpoints

## Requirements
- Ubuntu 22.04 LTS
- ROS 2 Humble
- PX4-Autopilot (built at ~/PX4-Autopilot)
- MAVROS

## Usage
```bash
python3 px4_autostart.py
```
