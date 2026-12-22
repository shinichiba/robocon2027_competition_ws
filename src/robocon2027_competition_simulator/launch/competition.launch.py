#!/usr/bin/env python3
"""Staged launch for a four-robot Gazebo / ROS 2 Lyrical competition."""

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
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit, OnProcessStart
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import Command, LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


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
    
def _color_to_rgba(color):
    """Convert a named color or 'r,g,b,a' string to an SDF RGBA value."""
    colors = {
        'blue': (0.1, 0.25, 0.9, 1.0),
        'red': (0.9, 0.1, 0.1, 1.0),
        'green': (0.1, 0.75, 0.2, 1.0),
        'yellow': (0.95, 0.8, 0.05, 1.0),
        'orange': (1.0, 0.35, 0.03, 1.0),
        'white': (0.9, 0.9, 0.9, 1.0),
        'black': (0.05, 0.05, 0.05, 1.0),
    }
    key = str(color).strip().lower()
    if key in colors:
        return colors[key]
    try:
        values = tuple(float(v.strip()) for v in key.split(','))
        if len(values) == 3:
            values = (*values, 1.0)
        if len(values) != 4 or any(v < 0.0 or v > 1.0 for v in values):
            raise ValueError
        return values
    except ValueError as exc:
        raise ValueError(
            "cube_color must be a named color or r,g,b[,a] values in [0,1]"
        ) from exc
def make_cube_grid(context):
    """
    Spawn a configurable grid of static 0.35 m cubes in Gazebo.

    cube_origin_x/y is the CENTER of the bottom-layer cube at grid index
    (0, 0), not the lower-left corner of the whole arrangement.
    """
    nx = int(LaunchConfiguration('cube_count_x').perform(context))
    ny = int(LaunchConfiguration('cube_count_y').perform(context))
    nz = int(LaunchConfiguration('cube_count_z').perform(context))
    size = float(LaunchConfiguration('cube_size').perform(context))
    size_mustika = float(LaunchConfiguration('mustika_size').perform(context))
    size_sky = float(LaunchConfiguration('cube_sky_block_size').perform(context))
    gap_x = float(LaunchConfiguration('cube_gap_x').perform(context))
    gap_y = float(LaunchConfiguration('cube_gap_y').perform(context))
    origin_x = float(LaunchConfiguration('cube_origin_x').perform(context))
    origin_y = float(LaunchConfiguration('cube_origin_y').perform(context))
    origin_red_x = float(LaunchConfiguration('cube_red_origin_x').perform(context))
    origin_red_y = float(LaunchConfiguration('cube_red_origin_y').perform(context))
    color = _color_to_rgba(LaunchConfiguration('cube_color').perform(context))
    color_red = _color_to_rgba('red')
    color_yellow = _color_to_rgba('yellow')
    delay = float(LaunchConfiguration('cube_start_delay').perform(context))

    if (
        min(nx, ny, nz) < 1
        or size <= 0.0
        or size_sky <= 0.0
        or gap_x < 0.0
        or gap_y < 0.0
        or delay < 0.0
    ):
        raise ValueError(
            'Cube counts and sizes must be positive; '
            'gaps and delay cannot be negative.'
        )
    
    
    rgba = ' '.join(f'{v:1.0f}' for v in color)
    rgba_red = ' '.join(f'{v:1.0f}' for v in color_red) 
    rgba_yellow = ' '.join(f'{v:1.0f}' for v in color_yellow) 
    spawns = []
    index = 0
    for iz in range(nz):
        for iy in range(ny):
            for ix in range(nx):
                index += 1
                name = f'cube_blue_{index:02d}'
                x = origin_x + ix * (size + gap_x)
                y = origin_y + iy * (size + gap_y)
                z = (iz + 0.5) * size
                sdf = f"""<?xml version="1.0"?>
<sdf version="1.9">
  <model name="{name}">
    <static>false</static>
    <pose>{x:.4f} {y:.4f} {z:.4f} 0 0 0</pose>
    <link name="cube">
      <inertial>
        <mass>0.6</mass>
        <inertia>
          <ixx>0.01225</ixx><iyy>0.01225</iyy><izz>0.01225</izz>
          <ixy>0</ixy><ixz>0</ixz><iyz>0</iyz>
        </inertia>
      </inertial>
      <collision name="collision">
        <geometry><box><size>{size:.4f} {size:.4f} {size:.4f}</size></box></geometry>
        <surface><friction><ode><mu>10.1</mu><mu2>10.1</mu2></ode></friction></surface>
      </collision>
      <visual name="visual">
        <geometry><box><size>{size:.4f} {size:.4f} {size:.4f}</size></box></geometry>
        <material><ambient>{rgba}</ambient><diffuse>{rgba}</diffuse></material>
      </visual>
    </link>
  </model>
</sdf>
"""
                # ros_gz_sim create may override the <pose> in the SDF
                # string with its default spawn pose (0, 0, 0). Pass the
                # calculated world pose explicitly for every cube.
                spawns.append(Node(
                    package='ros_gz_sim',
                    executable='create',
                    name=f'spawn_{name}',
                    arguments=[
                        '-string', sdf,
                        '-name', name,
                        '-x', f'{x:.4f}',
                        '-y', f'{y:.4f}',
                        '-z', f'{z:.4f}',
                        '-R', '0',
                        '-P', '0',
                        '-Y', '0',
                    ],
                    output='screen',
                ))
    # Spawn red earth block
    index = 0           
    for iz in range(nz):
        for iy in range(ny):
            for ix in range(nx):
                index += 1
                name = f'cube_red_{index:02d}'
                x = origin_red_x + ix * (size + gap_x)
                y = origin_red_y + iy * (size + gap_y)
                z = (iz + 0.5) * size
                sdf = f"""<?xml version="1.0"?>
<sdf version="1.9">
  <model name="{name}">
    <static>false</static>
    <pose>{x:.4f} {y:.4f} {z:.4f} 0 0 0</pose>
    <link name="cube">
      <inertial>
        <mass>0.6</mass>
        <inertia>
          <ixx>0.01225</ixx><iyy>0.01225</iyy><izz>0.01225</izz>
          <ixy>0</ixy><ixz>0</ixz><iyz>0</iyz>
        </inertia>
      </inertial>
      <collision name="collision">
        <geometry><box><size>{size:.4f} {size:.4f} {size:.4f}</size></box></geometry>
        <surface><friction><ode><mu>10.1</mu><mu2>10.1</mu2></ode></friction></surface>
      </collision>
      <visual name="visual">
        <geometry><box><size>{size:.4f} {size:.4f} {size:.4f}</size></box></geometry>
        <material><ambient>{rgba_red}</ambient><diffuse>{rgba_red}</diffuse></material>
      </visual>
    </link>
  </model>
</sdf>
"""
                # ros_gz_sim create may override the <pose> in the SDF
                # string with its default spawn pose (0, 0, 0). Pass the
                # calculated world pose explicitly for every cube.
                spawns.append(Node(
                    package='ros_gz_sim',
                    executable='create',
                    name=f'spawn_{name}',
                    arguments=[
                        '-string', sdf,
                        '-name', name,
                        '-x', f'{x:.4f}',
                        '-y', f'{y:.4f}',
                        '-z', f'{z:.4f}',
                        '-R', '0',
                        '-P', '0',
                        '-Y', '0',
                    ],
                    output='screen',
                ))

    footprint_x = nx * size + max(0, nx - 1) * gap_x
    footprint_y = ny * size + max(0, ny - 1) * gap_y
    footprint_z = nz * size
    print(
        f'[cube_grid] Spawning {index} cubes; footprint '
        f'{footprint_x:.2f} x {footprint_y:.2f} x {footprint_z:.2f} m; '
        f'first cube center=({origin_x:.2f}, {origin_y:.2f}).'
    )

      # Spawn 12 skyblocks theo bo cuc 5x5 trong hinh (bo trong o giua).
    # vertical = trai/phai (chia theo truc X); horizontal = tren/duoi (chia theo truc Y).
    sky_pattern = [
        (0, 0, 'horizontal', 'red'),
        (2, 0, 'vertical',   'blue'),
        (4, 0, 'horizontal', 'blue'),
        (1, 1, 'vertical',   'red'),
        (3, 1, 'vertical',   'red'),
        (0, 2, 'horizontal', 'blue'),
        (4, 2, 'horizontal', 'red'),
        (1, 3, 'vertical',   'blue'),
        (3, 3, 'vertical',   'blue'),
        (0, 4, 'horizontal', 'red'),
        (2, 4, 'vertical',   'red'),
        (4, 4, 'horizontal', 'blue'),
    ]

    sky_gap = 0.2
    sky_origin_x = -0.4
    sky_origin_y = -4.65
    index = 0

    for col, row, split_direction, first_color in sky_pattern:
        index += 1
        name = f'cube_sky_{index:02d}'
        x = sky_origin_x + col * size_sky 
        y = sky_origin_y + row * size_sky
        z = 0.5 * size_sky

        first_rgba = rgba_red if first_color == 'red' else rgba
        second_rgba = rgba if first_color == 'red' else rgba_red

        if split_direction == 'vertical':
            first_pose = f'{-size_sky / 4:.4f} 0 0 0 0 0'
            second_pose = f'{size_sky / 4:.4f} 0 0 0 0 0'
            half_size = f'{size_sky / 2:.4f} {size_sky:.4f} {size_sky:.4f}'
        else:
            first_pose = f'0 {size_sky / 4:.4f} 0 0 0 0'
            second_pose = f'0 {-size_sky / 4:.4f} 0 0 0 0'
            half_size = f'{size_sky:.4f} {size_sky / 2:.4f} {size_sky:.4f}'

        sdf = f'''<?xml version="1.0"?>
<sdf version="1.9">
  <model name="{name}">
    <static>false</static>
    <pose>{x:.4f} {y:.4f} {z:.4f} 0 0 0</pose>
    <link name="cube">
      <inertial>
        <mass>0.22</mass>
        <inertia>
          <ixx>0.00147</ixx><iyy>0.00147</iyy><izz>0.00147</izz>
          <ixy>0</ixy><ixz>0</ixz><iyz>0</iyz>
        </inertia>
      </inertial>
      <collision name="collision">
        <geometry><box><size>{size_sky:.4f} {size_sky:.4f} {size_sky:.4f}</size></box></geometry>
        <surface><friction><ode><mu>10.1</mu><mu2>10.1</mu2></ode></friction></surface>
      </collision>
      <visual name="visual_first_half">
        <pose>{first_pose}</pose>
        <geometry><box><size>{half_size}</size></box></geometry>
        <material><ambient>{first_rgba}</ambient><diffuse>{first_rgba}</diffuse></material>
      </visual>
      <visual name="visual_second_half">
        <pose>{second_pose}</pose>
        <geometry><box><size>{half_size}</size></box></geometry>
        <material><ambient>{second_rgba}</ambient><diffuse>{second_rgba}</diffuse></material>
      </visual>
    </link>
  </model>
</sdf>
'''
        spawns.append(Node(
            package='ros_gz_sim',
            executable='create',
            name=f'spawn_{name}',
            arguments=[
                '-string', sdf,
                '-name', name,
                '-x', f'{x:.4f}',
                '-y', f'{y:.4f}',
                '-z', f'{z:.4f}',
                '-R', '0',
                '-P', '0',
                '-Y', '0',
            ],
            output='screen',
        ))

    print(
        f'[cube_grid] Spawning {index} two-color skyblocks; '
        f'cube size={size_sky:.2f} m; grid spacing={size_sky + sky_gap:.2f} m.'
    )
    # Spawn Mustika
    index = 1 
    name = f'mustika_{index:02d}'          
    x = 0.0
    y = 4.250
    z = 0.61
    sdf = f"""<?xml version="1.0"?>
<sdf version="1.9">
  <model name="{name}">
    <static>false</static>
    <pose>{x:.4f} {y:.4f} {z:.4f} 0 0 0</pose>
    <link name="cube">
      <inertial>
        <mass>0.27</mass>
        <inertia>
          <ixx>0.01225</ixx><iyy>0.01225</iyy><izz>0.01225</izz>
          <ixy>0</ixy><ixz>0</ixz><iyz>0</iyz>
        </inertia>
      </inertial>
      <collision name="collision">
        <geometry><sphere><radius>{size_mustika / 2:.4f}</radius></sphere></geometry>
        <surface><friction><ode><mu>10.1</mu><mu2>10.1</mu2></ode></friction></surface>
      </collision>
      <visual name="visual">
        <geometry><sphere><radius>{size_mustika / 2:.4f}</radius></sphere></geometry>
        <material><ambient>{rgba_yellow}</ambient><diffuse>{rgba_yellow}</diffuse></material>
      </visual>
    </link>
  </model>
</sdf>
"""
    # ros_gz_sim create may override the <pose> in the SDF
    # string with its default spawn pose (0, 0, 0). Pass the
    # calculated world pose explicitly for every cube.
    spawns.append(Node(
        package='ros_gz_sim',
        executable='create',
        name=f'spawn_{name}',
        arguments=[
            '-string', sdf,
            '-name', name,
            '-x', f'{x:.4f}',
            '-y', f'{y:.4f}',
            '-z', f'{z:.4f}',
            '-R', '0',
            '-P', '0',
            '-Y', '0',
        ],
        output='screen',
    ))
    # Stagger create requests so Gazebo receives them one at a time.
    return [TimerAction(
        period=delay,
        actions=[
            TimerAction(period=i * 0.25, actions=[spawn])
            for i, spawn in enumerate(spawns)
        ],
    )]


def generate_launch_description():
    package_share = get_package_share_directory('robocon2027_competition_simulator')
    world_file = os.path.join(
        package_share, 'worlds', 'robocon2027_arena.sdf'
    )
    # =========================================================
    # set_env_action
    # =========================================================
    # 1. Định nghĩa đường dẫn tới thư mục models của bạn
    # Sử dụng os.path.expanduser('~') để thay thế cho dấu '~' trong Python
    models_path = os.path.join(package_share, 'models')

    # Nếu hệ thống đã có sẵn biến GZ_SIM_RESOURCE_PATH, ta sẽ cộng chuỗi nối tiếp nó
    current_gz_path = os.environ.get('GZ_SIM_RESOURCE_PATH', '')
    if current_gz_path:
        full_gz_path = f"{models_path}:{current_gz_path}"
    else:
        full_gz_path = models_path

    # 2. Tạo hành động cấu hình biến môi trường cho Gazebo
    set_env_action = SetEnvironmentVariable(
        name='GZ_SIM_RESOURCE_PATH', 
        value=full_gz_path
    )
    
    robot_BR_red = make_robot(
        'robot_BR_red', -4.35, -5.15, 0.0,
        LaunchConfiguration('robot_red_color'), package_share,
    )
    robot_BR_blue = make_robot(
        'robot_BR_blue', 4.35, -5.15, 0.0,
        LaunchConfiguration('robot_blue_color'), package_share,
    )
    robot_TR_red = make_robot(
        'robot_TR_red', -5.15, -5.15, 0.0,
        LaunchConfiguration('robot_red_color'), package_share,
    )
    robot_TR_blue = make_robot(
        'robot_TR_blue', 5.15, -5.15, 0.0,
        LaunchConfiguration('robot_blue_color'), package_share,
    )
    
    # All four robots share the same staged startup procedure.
    robots = (robot_BR_red, robot_BR_blue, robot_TR_red, robot_TR_blue)
    # robots = (robot_BR_red, robot_BR_blue)
    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(
            get_package_share_directory('ros_gz_sim'),
            'launch', 'gz_sim.launch.py',
        )),
        launch_arguments={
            'gz_args': ['-r -v 2 ', world_file],
        }.items(),
    )

    clock_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='clock_bridge',
        arguments=['/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock'],
        output='screen',
    )
    # Separate cube-grid generator; it starts after Gazebo and clock_bridge.
    cube_grid = RegisterEventHandler(OnProcessStart(
        target_action=clock_bridge,
        on_start=OpaqueFunction(function=make_cube_grid),
    ))
    competition_manager = Node(
        package='robocon2027_competition_simulator',
        executable='competition_manager',
        name='competition_manager',
        output='screen',
        parameters=[{
            'use_sim_time': True,
            'match_duration_sec': 180.0,
        }],
    )
    odom_tf_splitter = Node(
    package='robocon2027_competition_simulator',
    executable='odom_tf_splitter',
    name='odom_tf_splitter',
    output='screen',
    parameters=[
        {'use_sim_time': True}
        ]   
    )
    # This node ONLY reads the two isolated TF trees and publishes
    # a visualization copy on /tf_viz and /tf_static_viz.
    # It does not publish to /tf or /tf_static.
    tf_aggregator = Node(
        package='robocon2027_competition_simulator',
        executable='tf_aggregator',
        name='tf_aggregator',
        output='screen',
        parameters=[{
            'use_sim_time': True,
            # Visualization-only anchors: map frames are placed at the
            # corresponding initial Gazebo spawn poses.
            'robot_BR_red_map_x': -5.0,
            'robot_BR_red_map_y': -5.0,
            'robot_BR_red_map_yaw': 0.0,
            'robot_BR_blue_map_x': 4.5,
            'robot_BR_blue_map_y': -5.0,
            'robot_BR_blue_map_yaw': 0.0,
        }]
    )

    # A robot is considered ready only after all four controller spawners
    # have exited successfully. Once BOTH robots are ready, start SLAM.
    ready_robots = set()

    def robot_ready_callback(robot_name):
        def _on_exit(event, context):
            if event.returncode != 0:
                return [LogError(
                    msg=f'[{robot_name}] controller spawner failed '
                        f'(exit code {event.returncode}); stopping staged startup.'
                )]

            ready_robots.add(robot_name)
            if len(ready_robots) < len(robots):
                return [LogInfo(
                    msg=f'[{robot_name}] controllers ready; waiting for the other robot.'
                )]

            actions = [
                LogInfo(msg='All four robots are spawned and their controllers are active.'),
                competition_manager,odom_tf_splitter,tf_aggregator,
            ]
                # Start SLAM independently from Nav2
            if LaunchConfiguration('start_slam').perform(context).lower() == 'true':
                actions.append(TimerAction(
                    period=2.0,
                    actions=[robot['slam'] for robot in robots],
                 ))
                # Start lifecycle managers only after the SLAM processes exist.
                actions.append(TimerAction(
                    period=5.0,
                    actions=[robot['slam_manager'] for robot in robots],
                ))
             # Start Nav2 only when requested
            if LaunchConfiguration('start_navigation').perform(context).lower() == 'true':
                actions.append(TimerAction(
                period=13.0,
                actions=[robot['nav2'] for robot in robots]
                ))
            return actions
        return _on_exit

    event_handlers = []
    for robot in robots:
        ns = robot['namespace']
        spawners = robot['spawners']

        # Spawn the entity first. Only after ros_gz_sim/create exits
        # successfully do we start the sensor bridge and first controller.
        def after_spawn(event, context, scan_bridge=robot['scan_bridge'],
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
            target_action=robot['spawn'],
            on_exit=after_spawn,
        )))

        # Serialize controller loading for each controller_manager.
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
                target_action=current_spawner,
                on_exit=next_controller,
            )))

        # The last spawner is the readiness signal for this robot.
        event_handlers.append(RegisterEventHandler(OnProcessExit(
            target_action=spawners[-1],
            on_exit=robot_ready_callback(ns),
        )))

    return LaunchDescription([
        DeclareLaunchArgument(
            'start_slam',
            default_value='false',
            description='Start SLAM Toolbox'
        ),
        DeclareLaunchArgument(
            'start_navigation', default_value='false',
            description='Start SLAM Toolbox and Nav2 after both robots are ready',
        ),
        DeclareLaunchArgument(
            'robot_red_color', default_value='red',
            description='Robot red body color',
        ),
        DeclareLaunchArgument(
            'robot_blue_color', default_value='blue',
            description='Robot blue body color',
        ),
        DeclareLaunchArgument('cube_count_x', default_value='5',
                              description='Number of cubes along X'),
        DeclareLaunchArgument('cube_count_y', default_value='2',
                              description='Number of cubes along Y'),
        DeclareLaunchArgument('cube_count_z', default_value='2',
                              description='Number of cube layers along Z'),
        DeclareLaunchArgument('cube_origin_x', default_value='3.675',
                              description='X center of the first bottom cube (m)'),
        DeclareLaunchArgument('cube_origin_y', default_value='4.675',
                              description='Y center of the first bottom cube (m)'),
        DeclareLaunchArgument('cube_red_origin_x', default_value='-5.325',
                              description='X center of the first bottom cube (m)'),
        DeclareLaunchArgument('cube_red_origin_y', default_value='4.675',
                              description='Y center of the first bottom cube (m)'),
        DeclareLaunchArgument('cube_size', default_value='0.35',
                              description='Cube edge length (m)'),
        DeclareLaunchArgument('cube_sky_block_size', default_value='0.20',
                              description='cube_sky_block_size edge length (m)'), 
        DeclareLaunchArgument('mustika_size', default_value='0.21',
                              description='mustika_size sphere diameter (m)'),                    
        DeclareLaunchArgument('cube_gap_x', default_value='0.06',
                              description='Gap between neighboring cubes (m) along x axia'),  
        DeclareLaunchArgument('cube_gap_y', default_value='0.15',
                              description='Gap between neighboring cubes (m) along y axis'),                          
        DeclareLaunchArgument('cube_color', default_value='blue',
                              description='Cube color: blue/red/green/yellow/orange/white/black or r,g,b[,a]'),
        DeclareLaunchArgument('cube_start_delay', default_value='5.0',
                              description='Seconds to wait after launch actions before spawning cubes'),
        DeclareLaunchArgument('homework', default_value='false',
                              description='Simple gazebo simulation for doing home work Autonomous car course HUST'),
        set_env_action,
        gazebo,
        clock_bridge,
        cube_grid,
        *[robot['state_publisher'] for robot in robots],
        # Give robot_state_publisher time to publish robot_description before spawn.
        TimerAction(
            period=5.0,
            actions=[robot['spawn'] for robot in robots],
        ),
        *event_handlers,
    ])
