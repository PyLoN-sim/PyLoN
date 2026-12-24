std_msgs/Header header
string vessel_id
string controller_id
string lease_id
uint64 sequence
string id
bool enabled
float64 target_angular_velocity
float64 steering_angle
float64 max_drive_torque
float64 timeout_sec
# Normalized service brake [0,1]; independent of motor enabled.
float64 brake

uint8 SPEED=0
uint8 TORQUE=1
uint8 FORCE=2
uint8 drive_mode
float64 drive_effort
bool explicit_limit
