"""Local, explicit opt-in only. No save data is sent over ROS."""
import os
import re
import uuid
from pathlib import Path
from pylon_interfaces.srv import Experiment
from pylon_interfaces.msg import StepBatch, StepResult
from ..step_control import step_command, step_fields

LABEL = re.compile(r'Lab-[A-Za-z0-9_-]{1,50}')


class ExperimentService:
    def __init__(self, bridge, directory):
        self.root = Path(directory).resolve(strict=True)
        if self.root.name != 'PyLoNLab' or not self.root.is_dir():
            raise ValueError('expected dedicated PyLoNLab queue')
        self.service = bridge.create_service(Experiment, bridge.topic_prefix+'/lab/experiment', self.call)
        self.bridge = bridge
        self.step_result = bridge.create_publisher(StepResult, bridge.topic_prefix+'/lab/step/result', 10)
        self.step_request = bridge.create_subscription(StepBatch, bridge.topic_prefix+'/lab/step/batch',
                                                       self.step, 1)

    def step(self, message):
        try:
            packet = step_command(message, self.bridge.session.key)
            self.bridge.connection.send_command(packet)
        except (ValueError, OSError, OverflowError) as exc:
            self.bridge.get_logger().warning(f"Step batch not forwarded: {exc}")

    def publish_step(self, packet, _address):
        try:
            msg = StepResult(**step_fields(packet))
            msg.header.stamp = self.bridge.flight.stamp_for_universal_time(msg.universal_time)
            self.step_result.publish(msg)
        except (KeyError, ValueError, TypeError, OverflowError, AssertionError) as exc:
            self.bridge.get_logger().warning(f"Invalid step result: {exc}")

    def call(self, req, response):
        try:
            if req.action == req.LIST:
                response.fixtures = [x for x in (self.root/'fixtures.txt').read_text().splitlines() if LABEL.fullmatch(x)]
                response.accepted = True
                response.reason = "catalog"
                return response
            name = {req.LOAD:'load', req.SAVE:'save', req.INSPECT:'inspect', req.PAUSE:'time',
                    req.RESUME:'time', req.ADVANCE:'time'}[req.action]
            if name in ('load','save') and not LABEL.fullmatch(req.label):
                raise ValueError("invalid label")
            if req.action == req.ADVANCE and not 1 <= req.steps <= 500:
                raise ValueError("invalid step count")
            data = {req.PAUSE:'pause',req.RESUME:'resume',req.ADVANCE:str(req.steps),
                    req.INSPECT:'inspect'}.get(req.action, req.label)
            tmp = self.root/(uuid.uuid4().hex+'.tmp')
            with tmp.open('x') as f:
                f.write(data)
            try:
                # link is exclusive, atomic and never replaces an outstanding request.
                os.link(tmp, self.root/(name+'.request'))
            finally:
                tmp.unlink()
            response.accepted = True
            response.reason = "queued; wait for simulator and fixture confirmation"
        except (KeyError, OSError, ValueError) as exc:
            response.reason = str(exc)
        return response
