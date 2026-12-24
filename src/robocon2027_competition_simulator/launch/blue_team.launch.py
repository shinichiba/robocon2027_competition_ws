#!/usr/bin/env python3
"""Distributed Robocon 2027 launch files for ROS 2 Lyrical / Gazebo."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    IncludeLaunchDescription,
    OpaqueFunction,
    LogError,
    LogInfo,
    RegisterEventHandler,
    TimerAction,
    SetEnvironmentVariable,
)
from launch.event_handlers import OnProcessExit, OnProcessStart
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import Command, LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def configure_gazebo_network(context):
    """Use one Gazebo Transport partition and optionally pin this host to LAN IP."""
    partition = LaunchConfiguration('gz_partition').perform(context).strip()
    host_ip = LaunchConfiguration('gz_ip').perform(context).strip()
    actions = [SetEnvironmentVariable(name='GZ_PARTITION', value=partition)]
    if host_ip:
        actions.append(SetEnvironmentVariable(name='GZ_IP', value=host_ip))
    return actions

CONTROLLERS = (
    'joint_state_broadcaster',
    'diff_drive_controller',
    'lift_position_controller',
    'gripper_position_controller',
    'slide_position_controller',
    'wrist_roll_position_controller',
    'wrist_pitch_position_controller',
)


def make_robot(ns, x, y, yaw, color, package_share):
    """Create one robot's nodes. Controller spawners are launched sequentially."""
    xacro_file = os.path.join(
        # package_share, 'urdf', 'competition_robot_BR_blue.urdf.xacro'
        package_share, 'urdf', f'competition_{ns}.urdf.xacro'
    )
    controller_file = os.path.join(
        package_share, 'config',f'controllers_{ns}.yaml'
    )

    robot_description = ParameterValue(
        Command([
        'xacro ', xacro_file,
        ' prefix:=', ns, '/',
        ' robot_ns:=', ns,
        ' robot_color:=', color,
        ]),
        value_type=str
    )
    state_publisher = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        namespace=ns,
        name='robot_state_publisher',
        output='screen',
        parameters=[{
            'robot_description': robot_description,
            'use_sim_time': True,
        }],
        remappings=[('/tf', 'tf'), ('/tf_static', 'tf_static')],
    )

    spawn = Node(
        package='ros_gz_sim',
        executable='create',
        name=f'{ns}_spawn',
        arguments=[
            '-name', ns,
            '-topic', f'/{ns}/robot_description',
            '-x', str(x),
            '-y', str(y),
            '-z', '0.0',
            '-Y', str(yaw),
        ],
        output='screen',
    )

    # Bridge the absolute Gazebo topic to the same absolute ROS topic.
    # This avoids relying on namespace-relative remapping for sensor data.
    scan_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name=f'{ns}_scan_bridge',
        arguments=[
            f'/{ns}/scan@sensor_msgs/msg/LaserScan[gz.msgs.LaserScan'
        ],
        output='screen',
    )

    # Bridge the Gazebo camera image to ROS 2 (Gazebo -> ROS).
    # The topic matches the <topic> configured in the camera sensor in Xacro.
    camera_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name=f'{ns}_camera_bridge',
        arguments=[
            f'/{ns}/camera/image@sensor_msgs/msg/Image[gz.msgs.Image'
        ],
        output='screen',
    )
    
    spawners = []
    for controller in CONTROLLERS:
        spawners.append(Node(
            package='controller_manager',
            executable='spawner',
            namespace=ns,
            name=f'spawner_{controller}',
            arguments=[
                controller,
                '--controller-manager', f'/{ns}/controller_manager',
                '--param-file', controller_file,
                '--controller-manager-timeout', '120',
            ],
            output='screen',
        ))

    slam = Node(
        package='slam_toolbox',
        executable='async_slam_toolbox_node',
        namespace=ns,
        name='slam_toolbox',
        output='screen',
        parameters=[
            os.path.join(package_share, 'config', 'slam.yaml'),
            {
                'use_sim_time': True,
                'map_frame': f'{ns}/map',
                'odom_frame': f'{ns}/odom',
                'base_frame': f'{ns}/base_footprint',
                'scan_topic': 'scan',
            },
        ],
        remappings=[
            ('/tf', 'tf'),
            ('/tf_static', 'tf_static'),
            ('/map', f'/{ns}/map'),
            ('/map_metadata', f'/{ns}/map_metadata'),
        ],
    )

    slam_lifecycle_manager = Node(
        package='nav2_lifecycle_manager',
        executable='lifecycle_manager',
        namespace=ns,
        name='lifecycle_manager_slam',
        output='screen',
        parameters=[{
            'use_sim_time': True,
            'autostart': True,
            'bond_timeout': 10.0,
            'node_names': ['slam_toolbox'],
        }],
    )

    nav2_launch_file = os.path.join(
        get_package_share_directory('nav2_bringup'),
        'launch', 'navigation_launch.py',
    )
    nav2 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(nav2_launch_file),
        launch_arguments={
            'namespace': ns,
            'use_sim_time': 'True',
            'autostart': 'True',
            'params_file': os.path.join(
                package_share, 'config', f'nav2_{ns}.yaml'
            ),
            'use_composition': 'False',
            # Do not respawn a node that repeatedly segfaults; expose the
            # original error instead of creating a rapid crash/restart loop.
            'respawn': 'False',
        }.items(),
    )

    return {
        'namespace': ns,
        'state_publisher': state_publisher,
        'spawn': spawn,
        'scan_bridge': scan_bridge,
        'camera_bridge': camera_bridge,
        'spawners': spawners,
        'slam': slam,
        'slam_manager': slam_lifecycle_manager,
        'nav2': nav2,
    }
def build_team_robots(package_share):
    return [
        make_robot(
            'robot_TR_blue', 5.15, -5.15, 0.0,
            LaunchConfiguration('robot_blue_color'), package_share,
        ),
        make_robot(
            'robot_BR_blue', 4.35, -5.15, 0.0,
            LaunchConfiguration('robot_blue_color'), package_share,
        ),
    ]


def generate_launch_description():
    """Run two robots for one team; Gazebo itself runs on Machine 1."""
    package_share = get_package_share_directory('robocon2027_competition_simulator')

    models_path = os.path.join(package_share, 'models')
    current_gz_path = os.environ.get('GZ_SIM_RESOURCE_PATH', '')
    full_gz_path = f"{models_path}:{current_gz_path}" if current_gz_path else models_path
    set_resource_path = SetEnvironmentVariable(
        name='GZ_SIM_RESOURCE_PATH', value=full_gz_path
    )

    robots = build_team_robots(package_share)

    ready_robots = set()

    def robot_ready_callback(robot_name):
        def _on_exit(event, context):
            if event.returncode != 0:
                return [LogError(
                    msg=f'[{robot_name}] controller startup failed '
                        f'(exit code {event.returncode}).'
                )]
            ready_robots.add(robot_name)
            if len(ready_robots) < len(robots):
                return [LogInfo(
                    msg=f'[{robot_name}] controllers ready; waiting for the other team robot.'
                )]
            actions = [LogInfo(msg='Both team robots are spawned and controllers are ready.')]
            if LaunchConfiguration('start_slam').perform(context).lower() == 'true':
                actions.append(TimerAction(
                    period=2.0,
                    actions=[robot['slam'] for robot in robots],
                ))
                actions.append(TimerAction(
                    period=5.0,
                    actions=[robot['slam_manager'] for robot in robots],
                ))
            if LaunchConfiguration('start_navigation').perform(context).lower() == 'true':
                actions.append(TimerAction(
                    period=13.0,
                    actions=[robot['nav2'] for robot in robots],
                ))
            return actions
        return _on_exit

    event_handlers = []
    for robot in robots:
        ns = robot['namespace']
        spawners = robot['spawners']

        def after_spawn(event, context,
                        scan_bridge=robot['scan_bridge'],
                        camera_bridge=robot['camera_bridge'],
                        first_spawner=spawners[0], robot_name=ns):
            if event.returncode != 0:
                return [LogError(
                    msg=f'[{robot_name}] Gazebo spawn failed '
                        f'(exit code {event.returncode}); controller startup skipped.'
                )]
            return [
                scan_bridge,
                camera_bridge,
                TimerAction(period=2.0, actions=[first_spawner]),
            ]

        event_handlers.append(RegisterEventHandler(OnProcessExit(
            target_action=robot['spawn'], on_exit=after_spawn,
        )))

        for index in range(len(spawners) - 1):
            current_spawner = spawners[index]
            next_spawner = spawners[index + 1]
            controller_name = CONTROLLERS[index]

            def next_controller(event, context, next_action=next_spawner,
                                robot_name=ns, current_name=controller_name):
                if event.returncode != 0:
                    return [LogError(
                        msg=f'[{robot_name}] {current_name} failed '
                            f'(exit code {event.returncode}); remaining controllers skipped.'
                    )]
                return [TimerAction(period=0.5, actions=[next_action])]

            event_handlers.append(RegisterEventHandler(OnProcessExit(
                target_action=current_spawner, on_exit=next_controller,
            )))

        event_handlers.append(RegisterEventHandler(OnProcessExit(
            target_action=spawners[-1], on_exit=robot_ready_callback(ns),
        )))

    return LaunchDescription([
        DeclareLaunchArgument(
            'gz_partition', default_value='robocon2027',
            description='Must match the GZ_PARTITION on Machine 1 and the other team PC',
        ),
        DeclareLaunchArgument(
            'gz_ip', default_value='',
            description='This computer Ethernet IP; set it to this PC LAN address',
        ),
        DeclareLaunchArgument('start_slam', default_value='false'),
        DeclareLaunchArgument('start_navigation', default_value='false'),
        DeclareLaunchArgument('robot_blue_color', default_value='blue'),
        OpaqueFunction(function=configure_gazebo_network),
        set_resource_path,
        *[robot['state_publisher'] for robot in robots],
        # Give robot_state_publisher time to publish robot_description before remote spawn.
        TimerAction(period=5.0, actions=[robot['spawn'] for robot in robots]),
        *event_handlers,
    ])
