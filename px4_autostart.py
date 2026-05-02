#!/usr/bin/env python3
"""
PX4 + Gazebo + MAVROS + Offboard Control — All-in-one autostart
Usage:  python3 px4_autostart.py
        python3 px4_autostart.py --no-offboard   # skip offboard node
        python3 px4_autostart.py --kill           # kill all running instances
"""

import subprocess
import time
import os
import sys
import signal
import argparse
import threading

# ─── Configuration ────────────────────────────────────────────────────────────
PX4_DIR        = os.path.expanduser("~/PX4-Autopilot")
BUILD_PATH     = os.path.join(PX4_DIR, "build/px4_sitl_default")
GAZEBO_SETUP   = "/usr/share/gazebo/setup.sh"
ROS_SETUP      = "/opt/ros/humble/setup.bash"
MAVROS_URL     = "udp://:14540@127.0.0.1:14557"

# ─── Colours ──────────────────────────────────────────────────────────────────
R  = "\033[31m"
G  = "\033[32m"
Y  = "\033[33m"
B  = "\033[34m"
M  = "\033[35m"
C  = "\033[36m"
W  = "\033[0m"
BO = "\033[1m"

def log(tag, color, msg):
    print(f"{color}{BO}[{tag}]{W} {msg}")

# ─── Process registry ─────────────────────────────────────────────────────────
procs = []

def register(p):
    procs.append(p)
    return p

_killing = False

def kill_all():
    global _killing
    if _killing:
        return
    _killing = True
    log("CLEANUP", R, "Killing all child processes...")
    for p in procs:
        try:
            p.terminate()
        except Exception:
            pass
    time.sleep(2)
    for p in procs:
        try:
            p.kill()
        except Exception:
            pass
    # Also kill any lingering sim processes
    for name in ["px4_sitl", "gzserver", "gzclient", "mavros_node"]:
        subprocess.run(["pkill", "-f", name], capture_output=True)
    log("CLEANUP", G, "Done.")

def signal_handler(sig, frame):
    global _killing
    if _killing:
        raise SystemExit(0)
    _killing = True
    print()
    kill_all()
    sys.exit(0)

signal.signal(signal.SIGINT,  signal_handler)
signal.signal(signal.SIGTERM, signal_handler)

# ─── Helpers ──────────────────────────────────────────────────────────────────
def run_sourced(cmd, label, cwd=None, wait=False):
    """Run a bash command with ROS + Gazebo sourced."""
    full = f"source {GAZEBO_SETUP} && source {ROS_SETUP} && {cmd}"
    log("LAUNCH", B, f"Starting {label}...")
    p = subprocess.Popen(
        ["bash", "-c", full],
        cwd=cwd or PX4_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True
    )
    register(p)
    if wait:
        p.wait()
    return p

def stream_output(p, label, color):
    """Stream subprocess output with a coloured label prefix."""
    def _stream():
        for line in p.stdout:
            line = line.rstrip()
            if line:
                print(f"{color}[{label}]{W} {line}")
    t = threading.Thread(target=_stream, daemon=True)
    t.start()
    return t

def wait_for_string(p, target, timeout=60, label=""):
    """Block until target string appears in process stdout or timeout."""
    deadline = time.time() + timeout
    for line in p.stdout:
        line = line.rstrip()
        if line:
            print(f"  {line}")
        if target in line:
            log("OK", G, f"{label} ready.")
            return True
        if time.time() > deadline:
            break
    return False

def source_env():
    """Build a shell environment dict with Gazebo + ROS + PX4 Gazebo paths sourced."""
    cmd = (
        f"source {GAZEBO_SETUP} && "
        f"source {ROS_SETUP} && "
        f"source {PX4_DIR}/Tools/simulation/gazebo-classic/setup_gazebo.bash "
        f"{PX4_DIR} {BUILD_PATH} && "
        f"env"
    )
    result = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, cwd=PX4_DIR)
    env = {}
    for line in result.stdout.splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            env[k] = v
    return env

# ─── Steps ────────────────────────────────────────────────────────────────────
def check_prerequisites():
    log("CHECK", C, "Verifying prerequisites...")
    ok = True

    if not os.path.isdir(PX4_DIR):
        log("ERROR", R, f"PX4-Autopilot not found at {PX4_DIR}")
        log("INFO",  Y, "Run: git clone https://github.com/PX4/PX4-Autopilot.git --recursive ~/PX4-Autopilot")
        ok = False

    if not os.path.isfile(GAZEBO_SETUP):
        log("ERROR", R, "Gazebo not found. Run: sudo apt install -y gazebo libgazebo-dev")
        ok = False

    if not os.path.isfile(ROS_SETUP):
        log("ERROR", R, "ROS 2 Humble not found at /opt/ros/humble")
        ok = False

    px4_bin = os.path.join(BUILD_PATH, "bin/px4")
    if not os.path.isfile(px4_bin):
        log("WARN", Y, "PX4 SITL not built yet — building now (this takes a few minutes)...")
        result = subprocess.run(
            ["bash", "-c",
             f"source {GAZEBO_SETUP} && source {ROS_SETUP} && "
             f"cd {PX4_DIR} && make px4_sitl_default gazebo-classic"],
            cwd=PX4_DIR
        )
        if result.returncode != 0:
            log("ERROR", R, "PX4 build failed.")
            ok = False
        else:
            log("OK", G, "PX4 SITL built successfully.")

    if not ok:
        sys.exit(1)

    log("OK", G, "All prerequisites satisfied.")


def kill_existing():
    global _killing
    log("CLEANUP", Y, "Killing any existing PX4/Gazebo/MAVROS processes...")
    for name in ["px4_sitl", "gzserver", "gzclient", "mavros_node"]:
        subprocess.run(["pkill", "-f", name], capture_output=True)
    time.sleep(2)


    _killing = False  # reset flag so normal operation continues

def launch_gazebo_px4():
    log("LAUNCH", B, "Starting Gazebo + PX4 SITL...")
    env = source_env()

    sitl_run = os.path.join(PX4_DIR, "Tools/simulation/gazebo-classic/sitl_run.sh")
    px4_bin  = os.path.join(BUILD_PATH, "bin/px4")

    cmd = f"{sitl_run} {px4_bin} none iris empty {PX4_DIR} {BUILD_PATH}"
    p = subprocess.Popen(
        ["bash", "-c", cmd],
        cwd=PX4_DIR,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True
    )
    register(p)

    log("WAIT", C, "Waiting for PX4 simulator connection (up to 60s)...")
    deadline = time.time() + 60
    connected = False
    lines_buffer = []
    for line in p.stdout:
        line = line.rstrip()
        if line:
            print(f"  {M}[PX4]{W} {line}")
        lines_buffer.append(line)
        if "Simulator connected" in line or "commander" in line.lower():
            connected = True
            break
        if time.time() > deadline:
            break

    stream_output(p, "PX4", M)

    if connected:
        log("OK", G, "PX4 + Gazebo connected.")
    else:
        log("WARN", Y, "Timeout waiting for PX4 — it may still be starting. Continuing...")

    time.sleep(3)
    return p


def launch_mavros():
    log("LAUNCH", B, "Starting MAVROS...")
    cmd = (
        f"source {ROS_SETUP} && "
        f"ros2 launch mavros px4.launch fcu_url:={MAVROS_URL}"
    )
    p = subprocess.Popen(
        ["bash", "-c", cmd],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True
    )
    register(p)

    log("WAIT", C, "Waiting for MAVROS heartbeat (up to 30s)...")
    deadline = time.time() + 30
    connected = False
    for line in p.stdout:
        line = line.rstrip()
        if line:
            print(f"  {C}[MAVROS]{W} {line}")
        if "GOT HEARTBEAT" in line or "Got HEARTBEAT" in line or "connected" in line.lower():
            connected = True
            break
        if time.time() > deadline:
            break

    stream_output(p, "MAVROS", C)

    if connected:
        log("OK", G, "MAVROS connected to PX4.")
    else:
        log("WARN", Y, "Timeout waiting for MAVROS heartbeat — it may still be connecting.")

    time.sleep(2)
    return p


def launch_offboard():
    log("LAUNCH", B, "Starting offboard setpoint node (target: x=0, y=0, z=5m)...")

    offboard_script = """
import rclpy
from rclpy.node import Node
from geometry_msgs.msg import PoseStamped

class OffboardControl(Node):
    def __init__(self):
        super().__init__('offboard_control_node')
        self.publisher = self.create_publisher(
            PoseStamped, '/mavros/setpoint_position/local', 10)
        self.timer = self.create_timer(0.1, self.timer_callback)
        self.msg = PoseStamped()
        self.msg.pose.position.x = 0.0
        self.msg.pose.position.y = 0.0
        self.msg.pose.position.z = 5.0
        self.msg.pose.orientation.w = 1.0
        self.count = 0

    def timer_callback(self):
        self.msg.header.stamp = self.get_clock().now().to_msg()
        self.msg.header.frame_id = 'map'
        self.publisher.publish(self.msg)
        self.count += 1
        if self.count % 20 == 0:
            self.get_logger().info('Streaming setpoint x=0.0 y=0.0 z=5.0 @ 10Hz')

def main():
    rclpy.init()
    node = OffboardControl()
    node.get_logger().info('Offboard node started.')
    rclpy.spin(node)
    node.destroy_node()
    rclpy.shutdown()

main()
"""

    tmp = "/tmp/offboard_node.py"
    with open(tmp, "w") as f:
        f.write(offboard_script)

    cmd = f"source {ROS_SETUP} && python3 {tmp}"
    p = subprocess.Popen(
        ["bash", "-c", cmd],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True
    )
    register(p)
    stream_output(p, "OFFBOARD", G)

    time.sleep(2)
    log("OK", G, "Offboard node streaming. Now switch PX4 to OFFBOARD mode:")
    log("CMD", Y, "  In PX4 console (pxh>):  commander mode offboard")
    log("CMD", Y, "  Then:                   commander arm")
    return p


def print_summary():
    print()
    print(f"{BO}{'─'*55}{W}")
    print(f"{G}{BO}  All systems running{W}")
    print(f"{'─'*55}")
    print(f"  {M}PX4 + Gazebo{W}   — Iris drone spawned in simulation")
    print(f"  {C}MAVROS{W}         — Bridging PX4 ↔ ROS 2 on {MAVROS_URL}")
    print(f"  {G}Offboard node{W}  — Publishing setpoint z=5m @ 10 Hz")
    print(f"{'─'*55}")
    print(f"  To arm & fly, type in the PX4 console (pxh>):")
    print(f"    {Y}commander mode offboard{W}")
    print(f"    {Y}commander arm{W}")
    print(f"{'─'*55}")
    print(f"  Press {R}Ctrl+C{W} to shut everything down cleanly.")
    print(f"{'─'*55}")
    print()


# ─── Main ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="PX4 + ROS2 + MAVROS autostart")
    parser.add_argument("--no-offboard", action="store_true", help="Skip offboard node")
    parser.add_argument("--kill",        action="store_true", help="Kill all running instances and exit")
    args = parser.parse_args()

    if args.kill:
        kill_existing()
        sys.exit(0)

    print()
    print(f"{BO}{B}  PX4 + Gazebo + MAVROS + Offboard — Autostart{W}")
    print(f"  Lab 1 | Ubuntu 22.04 | ROS 2 Humble")
    print()

    check_prerequisites()
    kill_existing()
    launch_gazebo_px4()
    launch_mavros()

    if not args.no_offboard:
        launch_offboard()

    print_summary()

    # Keep alive — wait for all processes
    try:
        while True:
            time.sleep(1)
            dead = [p for p in procs if p.poll() is not None]
            for p in dead:
                log("WARN", Y, f"A process exited unexpectedly (pid {p.pid})")
                procs.remove(p)
    except KeyboardInterrupt:
        pass
    finally:
        kill_all()


if __name__ == "__main__":
    main()
