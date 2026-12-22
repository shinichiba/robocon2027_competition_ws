#!/usr/bin/env python3
"""Keyboard teleoperation for any one of the four Robocon 2027 robots."""

import argparse
import math
import os
import select
import sys
import termios
import threading
import time
import tty

import rclpy
from rclpy.node import Node
from geometry_msgs.msg import TwistStamped
from std_msgs.msg import Float64MultiArray


ROBOTS = (
    "robot_BR_blue",
    "robot_BR_red",
    "robot_TR_blue",
    "robot_TR_red",
)


def build_help(robot_name):
    return f"""
================ ROBOT KEYBOARD TELEOP ================

Robot đang điều khiển: {robot_name}

ĐẾ ROBOT
  W / S : Tiến / Lùi
  A / D : Quay trái / Quay phải
  SPACE : Dừng đế robot

TAY MÁY
  I / K : Nâng / Hạ lift
  U / O : Đẩy slide ra / Thu slide vào
  T / G : Xoay wrist pitch (+ / -)
  Y / H : Xoay wrist roll (+ / -)
  J / L : Mở / Đóng gripper

TỐC ĐỘ ĐẾ
  Q / Z : Tăng / Giảm vận tốc tuyến tính
  E / C : Tăng / Giảm vận tốc góc

THOÁT
  Ctrl+C / Ctrl+Z / ESC

Lưu ý:
- Đế robot tiếp tục chạy theo lệnh gần nhất cho đến khi đổi lệnh
  hoặc nhấn SPACE.
- Các khớp tay máy được điều khiển theo vị trí đặt (position command).
- Khi thoát, chương trình gửi lệnh dừng đế robot.
=======================================================
"""


class RobotTeleop(Node):
    def __init__(self, robot_name):
        super().__init__("robot_keyboard_teleop")
        self.robot_name = robot_name
        self.ns = f"/{robot_name}"

        # Base: diff_drive_controller uses TwistStamped in this setup.
        self.cmd_vel_pub = self.create_publisher(
            TwistStamped,
            f"{self.ns}/diff_drive_controller/cmd_vel",
            10,
        )

        # Position command topics exposed by the controllers in the URDF.
        self.lift_pub = self.create_publisher(
            Float64MultiArray,
            f"{self.ns}/lift_position_controller/commands",
            10,
        )
        self.slide_pub = self.create_publisher(
            Float64MultiArray,
            f"{self.ns}/slide_position_controller/commands",
            10,
        )
        self.wrist_pitch_pub = self.create_publisher(
            Float64MultiArray,
            f"{self.ns}/wrist_pitch_position_controller/commands",
            10,
        )
        self.wrist_roll_pub = self.create_publisher(
            Float64MultiArray,
            f"{self.ns}/wrist_roll_position_controller/commands",
            10,
        )
        self.gripper_pub = self.create_publisher(
            Float64MultiArray,
            f"{self.ns}/gripper_position_controller/commands",
            10,
        )

        # Base velocity settings.
        self.linear_speed = 1.00       # m/s
        self.angular_speed = 0.80      # rad/s
        self.linear_speed_step = 0.10
        self.angular_speed_step = 0.10
        self.max_linear_speed = 3.00
        self.max_angular_speed = 4.00

        # Joint limits and command increments taken from the supplied Xacro.
        self.lift_min = -0.20
        self.lift_max = 1.30
        self.lift_step = 0.01
        self.lift_position = 0.00

        self.slide_min = 0.00
        self.slide_max = 0.30
        self.slide_step = 0.01
        self.slide_position = 0.00

        self.wrist_pitch_min = -math.pi
        self.wrist_pitch_max = math.pi
        self.wrist_pitch_step = 0.05
        self.wrist_pitch_position = 0.00

        self.wrist_roll_min = -math.pi
        self.wrist_roll_max = math.pi
        self.wrist_roll_step = 0.05
        self.wrist_roll_position = 0.00

        # Both finger joints have the same numeric command range.
        # Positive values move the fingers outward because their joint axes
        # are opposite in the supplied Xacro.
        self.gripper_min = -0.0825
        self.gripper_max = 0.0825
        self.gripper_step = 0.005
        self.gripper_position = 0.00

        self.linear_x = 0.0
        self.angular_z = 0.0
        self.lock = threading.Lock()

        # Publish base velocity continuously at 20 Hz.
        self.timer = self.create_timer(0.05, self.publish_velocity)

        self.get_logger().info(
            f"Teleop ready for {self.robot_name}. "
            f"Base topic: {self.ns}/diff_drive_controller/cmd_vel"
        )

    def publish_velocity(self):
        msg = TwistStamped()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = f"{self.robot_name}/base_footprint"
        msg.twist.linear.x = float(self.linear_x)
        msg.twist.angular.z = float(self.angular_z)
        self.cmd_vel_pub.publish(msg)

    def stop_base(self):
        self.linear_x = 0.0
        self.angular_z = 0.0
        self.publish_velocity()
        self.get_logger().info("Base stopped")

    def move(self, linear=0.0, angular=0.0):
        self.linear_x = float(linear)
        self.angular_z = float(angular)
        self.get_logger().info(
            f"Base: linear={self.linear_x:.2f} m/s, "
            f"angular={self.angular_z:.2f} rad/s"
        )

    @staticmethod
    def publish_position(publisher, positions):
        msg = Float64MultiArray()
        if isinstance(positions, (tuple, list)):
            msg.data = [float(value) for value in positions]
        else:
            msg.data = [float(positions)]
        publisher.publish(msg)

    def _set_joint_position(
        self, attribute, publisher, delta, lower, upper, label, unit
    ):
        current = getattr(self, attribute)
        target = max(lower, min(upper, current + delta))
        setattr(self, attribute, target)
        self.publish_position(publisher, target)
        self.get_logger().info(f"{label}: {target:.3f} {unit}")

    def lift_up(self):
        self._set_joint_position(
            "lift_position", self.lift_pub, self.lift_step,
            self.lift_min, self.lift_max, "Lift", "m"
        )

    def lift_down(self):
        self._set_joint_position(
            "lift_position", self.lift_pub, -self.lift_step,
            self.lift_min, self.lift_max, "Lift", "m"
        )

    def slide_out(self):
        self._set_joint_position(
            "slide_position", self.slide_pub, self.slide_step,
            self.slide_min, self.slide_max, "Slide", "m"
        )

    def slide_in(self):
        self._set_joint_position(
            "slide_position", self.slide_pub, -self.slide_step,
            self.slide_min, self.slide_max, "Slide", "m"
        )

    def wrist_pitch_positive(self):
        self._set_joint_position(
            "wrist_pitch_position", self.wrist_pitch_pub,
            self.wrist_pitch_step, self.wrist_pitch_min,
            self.wrist_pitch_max, "Wrist pitch", "rad"
        )

    def wrist_pitch_negative(self):
        self._set_joint_position(
            "wrist_pitch_position", self.wrist_pitch_pub,
            -self.wrist_pitch_step, self.wrist_pitch_min,
            self.wrist_pitch_max, "Wrist pitch", "rad"
        )

    def wrist_roll_positive(self):
        self._set_joint_position(
            "wrist_roll_position", self.wrist_roll_pub,
            self.wrist_roll_step, self.wrist_roll_min,
            self.wrist_roll_max, "Wrist roll", "rad"
        )

    def wrist_roll_negative(self):
        self._set_joint_position(
            "wrist_roll_position", self.wrist_roll_pub,
            -self.wrist_roll_step, self.wrist_roll_min,
            self.wrist_roll_max, "Wrist roll", "rad"
        )

    def gripper_open(self):
        self.gripper_position = min(
            self.gripper_position + self.gripper_step,
            self.gripper_max,
        )
        # URDF has two finger joints with opposite axes. Sending the same
        # positive value moves both fingers outward (opens the gripper).
        self.publish_position(
            self.gripper_pub,
            [self.gripper_position, self.gripper_position],
        )
        self.get_logger().info(
            f"Gripper open command: "
            f"[{self.gripper_position:.4f}, {self.gripper_position:.4f}] m"
        )

    def gripper_close(self):
        self.gripper_position = max(
            self.gripper_position - self.gripper_step,
            self.gripper_min,
        )
        self.publish_position(
            self.gripper_pub,
            [self.gripper_position, self.gripper_position],
        )
        self.get_logger().info(
            f"Gripper close command: "
            f"[{self.gripper_position:.4f}, {self.gripper_position:.4f}] m"
        )

    def handle_key(self, key):
        key = key.lower()

        # Base movement.
        if key == "w":
            self.move(linear=self.linear_speed)
        elif key == "s":
            self.move(linear=-self.linear_speed)
        elif key == "a":
            self.move(angular=self.angular_speed)
        elif key == "d":
            self.move(angular=-self.angular_speed)
        elif key == " ":
            self.stop_base()

        # Lift.
        elif key == "i":
            self.lift_up()
        elif key == "k":
            self.lift_down()

        # Slide.
        elif key == "u":
            self.slide_out()
        elif key == "o":
            self.slide_in()

        # Wrist pitch and roll.
        elif key == "t":
            self.wrist_pitch_positive()
        elif key == "g":
            self.wrist_pitch_negative()
        elif key == "y":
            self.wrist_roll_positive()
        elif key == "h":
            self.wrist_roll_negative()

        # Gripper.
        elif key == "j":
            self.gripper_open()
        elif key == "l":
            self.gripper_close()

        # Linear speed.
        elif key == "q":
            self.linear_speed = min(
                self.linear_speed + self.linear_speed_step,
                self.max_linear_speed,
            )
            if self.linear_x > 0:
                self.linear_x = self.linear_speed
            elif self.linear_x < 0:
                self.linear_x = -self.linear_speed
            self.get_logger().info(
                f"Linear speed: {self.linear_speed:.2f} m/s"
            )
        elif key == "z":
            self.linear_speed = max(
                0.0, self.linear_speed - self.linear_speed_step
            )
            if self.linear_x > 0:
                self.linear_x = self.linear_speed
            elif self.linear_x < 0:
                self.linear_x = -self.linear_speed
            self.get_logger().info(
                f"Linear speed: {self.linear_speed:.2f} m/s"
            )

        # Angular speed.
        elif key == "e":
            self.angular_speed = min(
                self.angular_speed + self.angular_speed_step,
                self.max_angular_speed,
            )
            if self.angular_z > 0:
                self.angular_z = self.angular_speed
            elif self.angular_z < 0:
                self.angular_z = -self.angular_speed
            self.get_logger().info(
                f"Angular speed: {self.angular_speed:.2f} rad/s"
            )
        elif key == "c":
            self.angular_speed = max(
                0.0, self.angular_speed - self.angular_speed_step
            )
            if self.angular_z > 0:
                self.angular_z = self.angular_speed
            elif self.angular_z < 0:
                self.angular_z = -self.angular_speed
            self.get_logger().info(
                f"Angular speed: {self.angular_speed:.2f} rad/s"
            )


def parse_arguments(argv):
    parser = argparse.ArgumentParser(
        description="Keyboard teleoperation for the four Robocon 2027 robots."
    )
    parser.add_argument(
        "--robot",
        required=True,
        choices=ROBOTS,
        help="Robot namespace to control.",
    )
    parsed, ros_args = parser.parse_known_args(argv)
    return parsed, ros_args


def main(args=None):
    cli_args = sys.argv[1:] if args is None else args
    options, ros_args = parse_arguments(cli_args)

    if not sys.stdin.isatty():
        print("Error: Run this program directly in an interactive terminal.")
        return 1

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)

    rclpy.init(args=ros_args)
    node = RobotTeleop(options.robot)

    executor_thread = threading.Thread(
        target=rclpy.spin,
        args=(node,),
        daemon=True,
    )
    executor_thread.start()

    print(build_help(options.robot))
    print("Nhan Ctrl+C, Ctrl+Z hoac ESC de dung robot va thoat.")

    try:
        tty.setraw(fd)
        while rclpy.ok():
            ready, _, _ = select.select([fd], [], [], 0.1)
            if not ready:
                continue

            key = os.read(fd, 1)
            if key in (b"\x03", b"\x1a", b"\x1b"):
                print("\r\nDang dung robot va thoat...")
                break

            try:
                node.handle_key(key.decode("utf-8"))
            except UnicodeDecodeError:
                continue

    except KeyboardInterrupt:
        print("\r\nNhan Ctrl+C - dang thoat...")

    finally:
        try:
            node.stop_base()
            time.sleep(0.15)
        except Exception as exc:
            print(f"Warning while stopping robot: {exc}")

        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        except Exception:
            pass

        if rclpy.ok():
            rclpy.shutdown()

        executor_thread.join(timeout=2.0)
        node.destroy_node()
        print("Da thoat chuong trinh.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
