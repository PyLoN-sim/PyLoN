# Opt-in PyLoNLab only. Stage one ordered batch while paused, then run one tick.
# Copy identity and realtime from a fresh paused SimulatorState.
# target_step must be its physics_step + 1. No buffering, seeking or separation.
string runtime_instance
string runtime_epoch
uint64 runtime_generation
uint64 target_step
float64 observed_realtime
ControlBatch command
