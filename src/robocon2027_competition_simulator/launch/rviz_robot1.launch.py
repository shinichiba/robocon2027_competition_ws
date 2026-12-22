#!/usr/bin/env python3
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    package_share = get_package_share_directory('robocon2027_competition_simulator')
    default_rviz_config = os.path.join(
        package_share, 'rviz', 'robot_BR_red_slam.rviz'
    )

    rviz_node = Node(
        package='rviz2',
        executable='rviz2',
        name='rviz2_robot_BR_red',
        namespace='robot_BR_red',
        output='screen',
        arguments=['-d', LaunchConfiguration('rviz_config')],
        parameters=[
        {'use_sim_time': True}
        ],
        remappings=[
            ('/tf', '/robot_BR_red/tf'),
            ('/tf_static', '/robot_BR_red/tf_static'),
        ],
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            'rviz_config',
            default_value=default_rviz_config,
            description='Path to RViz2 configuration',
        ),
        rviz_node,
    ])
