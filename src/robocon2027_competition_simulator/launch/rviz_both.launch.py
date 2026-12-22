import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():

    # 1. Tim duong dan file RViz mac dinh trong package
    package_share = get_package_share_directory('robocon2027_competition_simulator')

    default_rviz_config = os.path.join(
        package_share,
        'rviz',
        'both_robots.rviz'
    )

    # 2. Khai bao cac tham so launch
    rviz_config = LaunchConfiguration('rviz_config')

    robot_BR_red_map_x = LaunchConfiguration('robot_BR_red_map_x')
    robot_BR_red_map_y = LaunchConfiguration('robot_BR_red_map_y')
    robot_BR_red_map_yaw = LaunchConfiguration('robot_BR_red_map_yaw')

    robot_BR_blue_map_x = LaunchConfiguration('robot_BR_blue_map_x')
    robot_BR_blue_map_y = LaunchConfiguration('robot_BR_blue_map_y')
    robot_BR_blue_map_yaw = LaunchConfiguration('robot_BR_blue_map_yaw')

    return LaunchDescription([

        # 3. File RViz mac dinh
        DeclareLaunchArgument(
            'rviz_config',
            default_value=default_rviz_config,
            description='Duong dan file cau hinh RViz2'
        ),

        # 4. Vi tri map robot_BR_red trong he toa do world
        DeclareLaunchArgument('robot_BR_red_map_x', default_value='0.0'),
        DeclareLaunchArgument('robot_BR_red_map_y', default_value='0.0'),
        DeclareLaunchArgument('robot_BR_red_map_yaw', default_value='0.0'),

        # 5. Vi tri map robot_BR_blue trong he toa do world
        DeclareLaunchArgument('robot_BR_blue_map_x', default_value='0.0'),
        DeclareLaunchArgument('robot_BR_blue_map_y', default_value='0.0'),
        DeclareLaunchArgument('robot_BR_blue_map_yaw', default_value='0.0'),

        # 6. Tong hop TF cua hai robot
        Node(
            package='robocon2027_competition_simulator',
            executable='tf_aggregator',
            name='tf_aggregator',
            output='screen',
            parameters=[{'use_sim_time': True}],
        ),

        # 7. Gan map robot_BR_red vao world
        Node(
            package='tf2_ros',
            executable='static_transform_publisher',
            name='robot_BR_red_map_to_world',
            output='screen',
            arguments=[
                '--x', robot_BR_red_map_x,
                '--y', robot_BR_red_map_y,
                '--z', '0',
                '--yaw', robot_BR_red_map_yaw,
                '--pitch', '0',
                '--roll', '0',
                '--frame-id', 'world',
                '--child-frame-id', 'robot_BR_red/map',
            ],
            parameters=[{'use_sim_time': True}],
        ),

        # 8. Gan map robot_BR_blue vao world
        Node(
            package='tf2_ros',
            executable='static_transform_publisher',
            name='robot_BR_blue_map_to_world',
            output='screen',
            arguments=[
                '--x', robot_BR_blue_map_x,
                '--y', robot_BR_blue_map_y,
                '--z', '0',
                '--yaw', robot_BR_blue_map_yaw,
                '--pitch', '0',
                '--roll', '0',
                '--frame-id', 'world',
                '--child-frame-id', 'robot_BR_blue/map',
            ],
            parameters=[{'use_sim_time': True}],
        ),

        # 9. Mo RViz2 hien thi ca hai robot
        Node(
            package='rviz2',
            executable='rviz2',
            name='rviz2_both_robots',
            output='screen',
            arguments=['-d', rviz_config],
            parameters=[{'use_sim_time': True}],
        ),
    ])

