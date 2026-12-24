"""ROS adaptation of complete flight observations."""
from pylon_interfaces.msg import ControlSnapshot, FlightState, EngineState, SeparationState, WheelState, RcsState
from pylon_interfaces.msg import MotorState
from ..motor_packets import motor_state_from_packet
from ..observations import observation_fields, control_snapshot_from_packet
from ..flight_packets import flight_state_from_packet, VECTORS
from ..vehicle_packets import actuator_state_from_packet


def fill_identity(message, packet):
    for field, value in observation_fields(packet).items():
        setattr(message, field, value)


def flight_message(packet, stamp):
    message = FlightState()
    message.header.stamp, message.header.frame_id = stamp, 'base_link'
    fill_identity(message, packet)
    for field, value in flight_state_from_packet(packet).items():
        if field in VECTORS:
            getattr(message, field).x, getattr(message, field).y, getattr(message, field).z = value
        else:
            setattr(message, field, value)
    return message


def fill_wheel_feedback(message, state):
    message.applied_sequence = state["appliedSequence"]
    message.applied_drive_input = state["driveInput"]
    message.applied_torque_limit = state["maxDriveTorque"]
    message.normal_force = state["normalForce"]
    message.forward_slip = state["forwardSlip"]
    message.sideways_slip = state["sidewaysSlip"]


def motors_from_snapshot(packet, stamp):
    motors = packet.get('motors', [])
    if not isinstance(motors, list) or len(motors) > 256:
        raise ValueError('invalid motors')
    names = set()
    for raw in motors:
        if not isinstance(raw, dict) or raw.get('universalTime') != packet['flight']['universalTime']:
            raise ValueError('mixed motor observation')
        s = motor_state_from_packet(raw)
        if s.name in names:
            raise ValueError('duplicate motor')
        names.add(s.name)
        m = MotorState(id=s.name, name=s.name, motor_type=s.joint_type, enabled=s.engaged,
                       mode={'position': 0, 'velocity': 1, 'effort': 2}[s.command_mode],
                       position=s.position, velocity=s.velocity, effort=s.effort, current=s.current,
                       target=s.target, powered=s.powered, locked=s.locked, command_active=s.command_active)
        m.header.stamp, m.header.frame_id = stamp, 'base_link'
        yield m


def actuator_message(packet, stamp, kind):
    values = actuator_state_from_packet(packet)
    if kind in ('wheel', 'rcs'):
        state, name = values, values['name']
        if kind == "wheel":
            message = WheelState()
            fill_wheel_feedback(message, state)
            message.header.stamp = stamp
            message.header.frame_id = "base_link"
            message.id = name
            message.name = name
            message.enabled = bool(state.get("enabled", False))
            message.grounded = bool(state.get("grounded", False))
            message.angular_position = state["angularPosition"]
            message.angular_velocity = state["angularVelocity"]
            message.steering_angle = state["steeringAngle"]
            message.drive_torque = state["driveTorque"]
            message.brake_torque = state["brakeTorque"]
            message.slip = state["slip"]
            message.max_drive_torque = state["maxDriveTorque"]
            message.vessel_id = packet["vesselId"]
            message.wheel_count = state["wheelCount"]
            message.radius = state["radius"]
            message.rolling_sign = state["rollingSign"]
            message.steering_sign = state["steeringSign"]
            message.steering_enabled = bool(state.get("steeringEnabled", False))
            message.max_steering_angle = state["maxSteeringAngle"]
            for field, key in (("position", "position"), ("body_min", "bodyMin"), ("body_max", "bodyMax")):
                point = getattr(message, field)
                point.x, point.y, point.z = state[key]
            return message
        if kind == "rcs":
            message = RcsState()
            message.header.stamp = stamp
            message.header.frame_id = "base_link"
            message.id = name
            message.name = name
            message.enabled = bool(state.get("enabled", False))
            message.active = bool(state.get("active", False))
            message.flameout = bool(state.get("flameout", False))
            message.thrust = state["thrust"]
            message.max_thrust = state["maxThrust"]
            message.thrust_limit = state["thrustLimit"]
            message.command_active = bool(state.get("commandActive", False))
            return message
    message = EngineState() if kind == 'engine' else SeparationState()
    message.header.stamp, message.header.frame_id = stamp, 'base_link'
    fill_identity(message, packet)
    message.id = message.name = values['name']
    message.universal_time = float(packet['universalTime'])
    message.role = str(packet.get('role', ''))
    if kind == 'engine':
        fields = {'enabled':'enabled', 'operational':'operational', 'flameout':'flameout',
                  'throttle':'throttle', 'thrust':'thrust', 'max_thrust':'maxThrust',
                  'command_active':'commandActive', 'gimbal_available':'gimbalAvailable',
                  'gimbal_command_active':'gimbalCommandActive', 'gimbal_pitch':'gimbalPitch',
                  'gimbal_yaw':'gimbalYaw', 'gimbal_roll':'gimbalRoll'}
    else:
        fields = {'mechanism':'mechanism', 'available':'available', 'separated':'separated'}
    for field, key in fields.items():
        setattr(message, field, values[key])
    return message


class SnapshotService:
    def __init__(self, bridge):
        self.bridge = bridge
        self.latest = None
        self.publisher = bridge.create_publisher(ControlSnapshot, f'{bridge.topic_prefix}/control/snapshot', 10) if bridge.ground_truth_enabled else None

    def publish(self, packet):
        if self.publisher is None:
            return
        try:
            flight, engines, separations, wheels, rcs = control_snapshot_from_packet(packet, extended=True)
            key = (packet['runtimeInstance'], packet['runtimeEpoch'])
            sequence = packet['observationSequence']
            if self.latest is not None and self.latest[0] == key and sequence <= self.latest[1]:
                return
            stamp = self.bridge.flight.stamp_for_universal_time(flight['universalTime'])
            message = ControlSnapshot(flight=flight_message(flight, stamp),
                motors=list(motors_from_snapshot(packet, stamp)),
                physics_step=packet.get('physicsStep', 0),
                wheels=[actuator_message(value, stamp, 'wheel') for value in wheels],
                rcs=[actuator_message(value, stamp, 'rcs') for value in rcs],
                engines=[actuator_message(value, stamp, 'engine') for value in engines],
                separations=[actuator_message(value, stamp, 'separation') for value in separations])
            message.header = message.flight.header
        except (ValueError, KeyError) as exc:
            self.bridge.get_logger().warning(f'Invalid control snapshot: {exc}')
            return
        self.latest = key, sequence
        self.publisher.publish(message)
