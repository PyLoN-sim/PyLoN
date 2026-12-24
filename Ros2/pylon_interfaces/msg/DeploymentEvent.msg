# Read-only timeline. The identity and times below belong to the OBSERVATION.
# A replay through the currently active session never grants control authority.
std_msgs/Header header
string runtime_instance
string runtime_epoch
uint64 runtime_generation
string vessel_id
string run_id
uint64 event_sequence
uint64 physics_step
float64 universal_time
float64 realtime
string kind
string controller_id
uint64 command_sequence
string operation_id
PartTransition[<=128] changes
