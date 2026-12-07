Exercise 2
Kinematics and control of a differential drive vehicle

Sau khi chúng ta đã chạy được cách xây dựng bản đồ và chạy SLAM gắp nhả mẫu (Chưa thực sự gắp được vật) thì sẽ bắt đầu tìm hiểu từ đầu cách xây dựng các bước để điều khiển robot theo kiến thức đã học

1 Introduction
The goal of this exercise is to program and implement a closed-loop motion controller for a
differential-drive robot. For this two subtasks have to be solved.
1) Given desired forward and angular velocities of the robot, one should compute the
corresponding wheel velocities in order to make the robot drive accordingly.
2) Develop a controller that computes velocity commands to drive the robot to a specified
target position.
The solutions will be developed and implemented in gazebo simulator and tested within a
simulation environment.

2
Feed Forward Control
For a differential-drive robot, the kinematic model is described by the following equations:
r φ̇
r φ̇r
+ l
2
2
r φ̇r
r φ̇l
−
ω=
2l
2l
v=
(1)
where (v,ω) represent forward and rotational velocity of the robot platform, respectively, and
(φ̇r ,φ̇l ) the spinning speed of the right and left wheels. The wheel radius is given by r and l
denotes half of the inter-wheel distance.
Task: Use equations (1) to derive the the equations for φ̇r and φ̇l , respectively, as functions of
v and ω. Then edit  src/robocon2027_competition_simulator/homework/excercise_2/skid_steer_controller.py  in such a manner that it computes the spinning
speeds (φ̇r ,φ̇l ) based on the given velocities v and ω.
Validation: The feed forward controller can be evaluated by running the

 testCircleDrive.py script. This will directly select input velocities (v, ω ) such that, if the
controller is properly implemented, the robot will perform a circular trajectory of 0.5 m radius.

How to run  testCircleDrive.py script:

Terminal 1 Run simulatin with gazebo and two robot only, no Slam or navigation
cd ~/robot_competition_ws
colcon build --symlink-install
source install/setup.bash
ros2 launch robocon2027_competition_simulator competition.launch.py start_slam:=false start_navigation:=false
Terminal 2 Run skid_steer_controller
src/robocon2027_competition_simulator/homework/excercise_2$ python3  skid_steer_controller.py 

Terminal 3 Run testCircleDrive.py script with gazebo and two robot only, no Slam or navigation
ros2 launch robocon2027_competition_simulator competition.launch.py start_slam:=false start_navigation:=false

