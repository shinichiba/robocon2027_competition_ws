
#!/usr/bin/env python3

import rclpy
from rclpy.node import Node

from geometry_msgs.msg import TwistStamped
from std_msgs.msg import Float64MultiArray

import time


class SkidSteerController(Node):

    def __init__(self):
        super().__init__('skid_steer_controller')

        # Robot parameters
        self.declare_parameter('wheel_radius', 0.075)
        self.declare_parameter('wheel_separation', 0.825)
        self.declare_parameter('max_wheel_speed', 30.0)
        self.declare_parameter('cmd_vel_timeout', 0.5)

        self.wheel_radius = self.get_parameter(
            'wheel_radius').value

        self.wheel_separation = self.get_parameter(
            'wheel_separation').value

        self.max_wheel_speed = self.get_parameter(
            'max_wheel_speed').value

        self.cmd_vel_timeout = self.get_parameter(
            'cmd_vel_timeout').value

        # Subscribe cmd_vel (TwistStamped)
        self.subscription = self.create_subscription(
            TwistStamped,
            '/robot_BR_red/diff_drive_controller/cmd_vel',
            self.cmd_vel_callback,
            10
        )
        # Publish wheel velocity commands
        self.publisher = self.create_publisher(
            Float64MultiArray,
            '/robot_BR_red/wheel_velocity_controller/commands',
            10
        )

        self.last_cmd_time = time.monotonic()

        # Watchdog: stop robot if cmd_vel timeout
        self.timer = self.create_timer(
            0.1,
            self.watchdog_callback
        )

        self.get_logger().info(
            'Skid Steer Controller started'
        )

        self.get_logger().info(
            'Subscribing: /robot_BR_red/diff_drive_controller/cmd_vel'
        )

        self.get_logger().info(
            'Publishing: /robot_BR_red/wheel_velocity_controller/commands'
        )
    def cmd_vel_callback(self, msg):

        # Read TwistStamped
        vx = msg.twist.linear.x
        vy = msg.twist.linear.y
        wz = msg.twist.angular.z
        #Your code here ......................................
        # We have self.wheel_separation, self.wheel_radius
        # Skid steer kinematics
        #Before
        left_velocity = 1.0
        right_velocity = 1.0
        #After


        # End your code   ......................................
        # Publish 4 wheel velocities
        output = Float64MultiArray()

        output.data = [
            left_velocity,   # Left Front
            left_velocity,   # Left Rear
            right_velocity,  # Right Front
            right_velocity   # Right Rear
        ]

        self.publisher.publish(output)

        self.last_cmd_time = time.monotonic()
        self.get_logger().debug(
            f'Left: {left_velocity:.2f} rad/s, '
            f'Right: {right_velocity:.2f} rad/s'
        )

    def watchdog_callback(self):

        elapsed = time.monotonic() - self.last_cmd_time

        if elapsed > self.cmd_vel_timeout:

            # Stop all wheels
            output = Float64MultiArray()
            output.data = [0.0, 0.0, 0.0, 0.0]

            self.publisher.publish(output)

    def destroy_node(self):

        # Stop robot before shutting down
        output = Float64MultiArray()
        output.data = [0.0, 0.0, 0.0, 0.0]

        self.publisher.publish(output)

        super().destroy_node()


def main(args=None):

    rclpy.init(args=args)

    node = SkidSteerController()

    try:
        rclpy.spin(node)

    except KeyboardInterrupt:
        pass

    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()

