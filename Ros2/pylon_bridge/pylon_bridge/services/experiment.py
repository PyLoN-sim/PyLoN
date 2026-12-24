"""Local, explicit opt-in only. No save data is sent over ROS."""
import os
import re
import uuid
from pathlib import Path
from pylon_interfaces.srv import Experiment

LABEL = re.compile(r'Lab-[A-Za-z0-9_-]{1,50}')


class ExperimentService:
    def __init__(self, bridge, directory):
        self.root = Path(directory).resolve(strict=True)
        if self.root.name != 'PyLoNLab' or not self.root.is_dir():
            raise ValueError('expected dedicated PyLoNLab queue')
        self.service = bridge.create_service(Experiment, bridge.topic_prefix+'/lab/experiment', self.call)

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
