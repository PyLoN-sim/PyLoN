# Flight and actuator observations from one KSP Update frame. Step is the last completed physics callback.
std_msgs/Header header
FlightState flight
EngineState[] engines
SeparationState[] separations

WheelState[] wheels
RcsState[] rcs
uint64 physics_step
MotorState[] motors
