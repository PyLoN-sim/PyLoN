# Backward difference over two accepted heartbeats in the same flight epoch.
# Unity realtime is used for real_time_factor. This is not network latency.
std_msgs/Header header
string runtime_instance
string runtime_epoch
uint64 runtime_generation
string vessel_id
uint64 physics_step
uint64 observation_sequence
float64 universal_time
float64 delta_sim_sec
float64 delta_wall_sec
float64 real_time_factor
uint64 delta_steps
uint64 delta_frames
uint64 managed_bytes
bool paused
bool heartbeat_counter_valid
uint64 missing_heartbeats
