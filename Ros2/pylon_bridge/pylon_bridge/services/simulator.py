"""Publish simulator heartbeats without treating paused simulation time as packet loss."""

from dataclasses import fields
import time

from pylon_interfaces.msg import SimulatorState, SimulatorTiming
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

from ..simulator_packets import SimulatorObservation, SimulatorTracker, timing_fields


class SimulatorService:
    def __init__(self, bridge):
        self.bridge = bridge
        self.clock_pub = None
        self.timing_pub = None
        self.heartbeat_count = None
        if getattr(getattr(bridge, 'args', None), 'publish_clock', False):
            from rosgraph_msgs.msg import Clock
            self.clock_pub = bridge.create_publisher(Clock, '/clock', 1)
            self.timing_pub = bridge.create_publisher(SimulatorTiming, f'{bridge.topic_prefix}/simulator/timing', 10)
        self.tracker = SimulatorTracker()
        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                         durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.publisher = bridge.create_publisher(
            SimulatorState, f'{bridge.topic_prefix}/simulator/state', qos)

    def observe(self, packet):
        # Older v1 plugins still establish a flight session; they do not claim
        # the new explicit simulator-state contract.
        if 'observationSequence' not in packet:
            return
        try:
            previous = self.tracker.latest
            state = self.tracker.observe(packet, time.monotonic())
        except ValueError as exc:
            self.bridge.get_logger().warning(f'Invalid simulator heartbeat: {exc}')
            return
        if state is not None:
            if self.clock_pub and 0 <= state.universal_time < 2147483647:
                from rosgraph_msgs.msg import Clock
                self.clock_pub.publish(Clock(clock=self.bridge.flight.stamp_for_universal_time(state.universal_time)))
            self.publish(state)
            if self.timing_pub:
                count = packet.get("heartbeatSequence")
                sample = timing_fields(previous, state, self.heartbeat_count, count)
                self.heartbeat_count = count
                if sample is not None:
                    result = SimulatorTiming(**sample)
                    result.header.stamp = self.bridge.get_clock().now().to_msg()
                    self.timing_pub.publish(result)

    def expire(self):
        state = self.tracker.expire(time.monotonic(), self.bridge.args.topic_timeout_sec)
        if state is not None:
            self.publish(state)

    def publish(self, state):
        message = SimulatorState()
        message.header.stamp = self.bridge.get_clock().now().to_msg()
        for field in fields(SimulatorObservation):
            setattr(message, field.name, getattr(state, field.name))
        self.publisher.publish(message)
