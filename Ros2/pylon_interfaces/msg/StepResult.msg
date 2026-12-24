# A completed step acknowledges dispatch and an observed one-tick advance.
# Physical response must be checked separately in ControlSnapshot.
std_msgs/Header header
string runtime_instance
string runtime_epoch
uint64 runtime_generation
string vessel_id
string controller_id
uint64 sequence
uint64 target_step
uint64 before_step
uint64 physics_step
float64 before_time
float64 universal_time
float64 elapsed_wall_sec
bool dispatched
bool completed
string reason
