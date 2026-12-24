# Complete flight/engine/separation observation from one KSP Update frame.
std_msgs/Header header
FlightState flight
EngineState[] engines
SeparationState[] separations

WheelState[] wheels
RcsState[] rcs
uint64 physics_step
