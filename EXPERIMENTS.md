# Opt-in KSP experiment interface

Rebuild the plugin and all ROS interfaces together. The expanded ROS message definitions change type hashes. The default mod does not enable a fixture loader or disk logging. Use only an isolated, licensed KSP 1.12.5 copy and an isolated ROS domain on a trusted machine. Never mount the personal saves tree.

## Run and reset

Start the copy with `-pylonExperiment -pylonContacts -pylon-statePort=49320 -pylon-commandPort=49321`. Ports must be distinct, in 1024–65535. The instance UUID in the heartbeat identifies the process even when fixtures reuse a vessel UUID. Use a separate installation, save tree, log directory, UDP pair, ROS_DOMAIN_ID and queue for each worker.

Run `ros2 run pylon_bridge udp_bridge --port 49320 --command-port 49321 --publish-clock` and set `use_sim_time:=true` on consumers. The clock follows accepted session heartbeats (~10 Hz), including backward jumps on restore. UT must be nonnegative and fit in ROS signed seconds. Sensor timestamps use raw UT in this mode. The bridge UDP and expiry timers use steady time. A snapshot carries the Unity render observation number and the global FixedUpdate counter, which are different quantities. Clock updates do not provide a per-tick lockstep guarantee.

Put immutable sandbox flight fixtures under `saves/PyLoNLab/Lab-<label>.sfs` where the label contains 1–50 ASCII letters, digits, underscores or hyphens. Keep automatic persistent saves separate from the fixtures. Submit a single line to a new file in `PluginData/PyLoNLab` and atomically rename without replacement. Only one client may own this queue.

| Request | Content | Completion |
|---|---|---|
| load.request | fixture stem including Lab- | UTC-stamped .ready matching the instance and an initial survey CSV, then check fresh advancing telemetry, vessel and parts |
| inspect.request | inspect | closes the journal and writes a new survey CSV |
| save.request | unused fixture stem | KSP SaveMode.ABORT prevents overwriting existing saves. Verify the new file and fixtures.txt |
| time.request | pause, resume, or 1–500 while frozen | verify the actual counter change via simulator/state |
| quit.request | exact process ID | fresh request only, wait for process exit |

Optional `--experiment-dir /queue/PyLoNLab` exposes `/ksp_vessel/lab/experiment` (Experiment service) with LIST, LOAD, SAVE, INSPECT, PAUSE, RESUME, ADVANCE. Mount only the queue with hard-link support. Acceptance means enqueued. Check simulator and fixture confirmation before actuating. Queue access is equivalent to changing a running experiment. Do not expose to an untrusted domain. Use a paused sandbox at 1× for step tests. Real-time watchdogs run during pauses. Verify ownership again before resuming. KSP may schedule more than one tick in a frame.

A sibling `.initial` file next to the SFS optionally specifies `vessel_uuid_without_hyphens,height_increment_m,east_mps,north_mps` for a landed fixture. The loader checks identity, lifts by 55–500 m and sets bounded horizontal velocity once before issuing readiness. The terrain reference TSV comes from a separate downward ray grid for evaluation only. It must stay outside the control process.

A sibling `.fault` file optionally specifies one independent disturbance as `uuid,channel,persistent_part_id,start_delay_s,duration_s,gain`. The interval starts relative to fixture initialization. Supported channels are engine and wheel (attenuation of direct commands, 0–1), and lidar (gain 0, suppress scans). This is not physical detachment. The fault cannot increase power, take ownership, or target a different vessel. Use SeparationCommand for physical splits.

## Observations and actuation

* `/ksp_vessel/control/snapshot` includes flight, engine, separation, wheel, RCS and motor observations in one Update. Batches order renewal, stock flight, engines, motors, wheels, RCS and separation. These are one validated main-thread dispatch. Actual application depends on stock callbacks. No dedicated stock-fin or reaction-wheel torque measurement is inferred.
* Wheel commands default to angular velocity. TORQUE requests N·m and FORCE requests N at the wheel radius. The requested effort is converted to a bounded stock drive input. Zero max_drive_torque falls back to the stock cap unless explicit_limit is true. Inspect applied_sequence, applied_drive_input, applied_torque_limit, drive_torque, normal_force and Unity slip fields separately. Unity slip is not a calibrated tire slip angle.
* `/ksp_vessel/lab/structure` is a StructureState at about 10 Hz with the same entries as the structure TSV. Positions use FLU metres about CoM except the com entry, which is CoM relative to root, and inertia entries, whose position fields encode rows of a reconstructed SI tensor. The tensor sums unique Unity rigid bodies rotated into FLU and translated by the parallel axis theorem. Physicsless part masses can be folded into a parent body. Part value is kg including its resources. Resource key, value and limit mean resource name, units and capacity. Engine and RCS entries give arm, thrust direction, force and nominal upper bound in N. Engine thrust is shared equally among transforms. Use each column [direction, arm × direction] for a per-newton allocation matrix.
* `/ksp_vessel/lab/contact` carries enter/exit, part stays and wheel hits. All terrain stays are in the local TSV. The first contact point and normal use the active original body frame. The impulse is the magnitude reported by Unity scaled to N·s. An exit or wheel ray may have no point or impulse. Zero peer denotes environment, not proof of a specific terrain material. One physical collision may be reported by both probes. Pair IDs and times before counting. Recorders close on inspection, reload, shutdown or 600 wall seconds. Oversize UDP samples are omitted, not truncated. Disk logs are authoritative.
* After a split, verify the operation receipt, instance, original and resulting generation/epoch, active ID and retained inventory before taking a new lease. Missing packets cannot establish success.

The Mission 2 validation used the file queue, standard speed commands, engine and separation batches, LiDAR and the typed lab stream. Simulation pause/advance/resume was smoke-tested separately. Motor actuation, fault fixtures, additional workers and the optional service gateway need separate platform-specific integration tests.

