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
* `/ksp_vessel/lab/structure` is a StructureState at about 10 Hz with the same entries as the structure TSV. Positions use FLU metres about CoM except the com entry, which is CoM relative to root, and inertia entries, whose position fields encode rows of a reconstructed SI tensor. The tensor sums unique Unity rigid bodies rotated into FLU and translated by the parallel axis theorem. Physicsless part masses can be folded into a parent body. Part value is kg including its resources. Resource key, value and limit mean resource name, units and capacity. Engine and RCS entries give arm, thrust direction, force and nominal upper bound in N. Keys for engine and RCS rows are the module index and transform index separated by a slash. Initial releases used only the transform index. Engine thrust is shared equally among transforms. Use each column [direction, arm × direction] for a per-newton allocation matrix.
* `/ksp_vessel/lab/contact` carries enter/exit, part stays and wheel hits. All terrain stays are in the local TSV. The first contact point and normal use the active original body frame. The impulse is the magnitude reported by Unity scaled to N·s. Wheel ray hits use WheelHit point and normal independently of collision callbacks. They carry no physical impulse or impact speed. An exit may have no contact geometry. Zero peer denotes environment, not proof of a specific terrain material. One physical collision may be reported by both probes. Pair IDs and times before counting. Recorders close on inspection, reload, shutdown or 600 wall seconds. Oversize UDP samples are omitted, not truncated. Disk logs are authoritative. Entry, exit and initial wheel hit packets have two best-effort retries within the same epoch, using the original clock and identity. The bridge suppresses recently published duplicates. Session changes discard pending retries. Periodic contacts are not retried. Use the timestamps to order late packets. The ROS contact publisher retains 128 events for reliable transient-local readers joining after initialization. Filter by runtime instance and the epochs observed in the current trial, even when the vessel ID is unchanged. There is no delivery guarantee.
* After a split, verify the operation receipt, instance, original and resulting generation/epoch, active ID and retained inventory before taking a new lease. Missing packets cannot establish success.

A grounded wheel adds a `wheel_contact` entry with the contact point relative to CoM, surface normal, normal force in N and hit part ID as the key (0 for environment). The wheels TSV records every sample. The contact stream reports initial ground hits, changes of collider and part hits. For voxel maps and planning, keep these evaluation channels separate from sensor observations.

## Read-only analysis

```python
from pylon_bridge.laboratory import effectiveness, resource_delta, support_polygon

model = effectiveness(structure)
matrix = model.matrix  # six rows in FLU order Fx Fy Fz Mx My Mz
limits = model.limits_n
estimated_wrench = model.wrench()
hull_xy = support_polygon(structure)
balances = resource_delta(pre_split, post_split, separation=receipt)
```

`model.channels` gives the ordered (kind, persistent part, key) column IDs. Recompute after any geometry or session change. The matrix is per newton at each transform. Shared engines and stock RCS groups constrain which outputs can actually be commanded. The support hull is a projection onto the body XY plane. It omits landing legs and needs at least three noncollinear points for an area. Resource changes separate the net drop at retained parts, the last amount on removed parts and the initial amount on added parts. Changes include transfers, consumption and generation between samples. A controller must never use this helper to confer ownership.

Mission 2 used the file queue, speed commands, engine and separation batches, LiDAR and the typed lab stream. Separate KSP tests exercised all seven ROS experiment operations, five steps at 1×, timed engine, wheel and LiDAR suppression, RCS disable, wheel effort modes and the explicit zero cap. The wheel effort checks used unloaded wheels and confirmed the applied input. They do not measure ground traction. The same licensed game was also exercised in two independent copies with separate queues, ports, Docker networks and DDS domains, exchanging the assignment of four restored rover fixtures between workers. Independent motor actuation still needs a dedicated integration test.

## Verifying the retained side of a cut

The `RootSeparation` helper is for a single cut that leaves the active vessel ID and original root in place. It compares complete persistent part IDs, parent edges and part names. It rejects incomplete trees, extra or missing parts, mismatched receipts and an unexpected active child. A controller may remember the expected inventory before it sends a command.

```python
from pylon_bridge.deployment import RootSeparation, identity

plan = RootSeparation.plan(before, cut=first_part_on_detached_side)
# Issue a single separation through the owned lease and record its batch sequence.
# Wait for a completed receipt and a StructureState in the new epoch.
new_key = plan.confirm(after, receipt, operation_id=operation, actuator_id=actuator,
                       controller_id=controller, sequence=batch_sequence)
if not (new_key == identity(snapshot.flight) == identity(lifecycle) == identity(simulator)):
    raise RuntimeError("inconsistent target")
```

This check does not acquire control. Confirm sensor freshness and advancing time and request a **new** lease. A detached child, fairing with more than two resulting vessels or a re-rooted craft needs its own explicit policy. Use the structure only to check topology, never as a terrain or obstacle sensor.

## Isolated processes

The standard-library module `pylon_bridge.workers` separates paths, ports and DDS domains for already prepared sandbox installations. No game assets are provided. For each process prepare a physically separate game directory with `saves/PyLoNLab` and `PluginData/PyLoNLab` and an empty session output directory. Call `check_workers` before starting any bridge. Check RAM, disk capacity, existing processes, DDS domain use and container names at the host. Use one isolated network and one bridge per worker.

```python
from pathlib import Path
from pylon_bridge.workers import Worker, check_workers

pool = [Worker("lab-a", Path("game-a"), Path("logs-a"), 49330, 49331, 83),
        Worker("lab-b", Path("game-b"), Path("logs-b"), 49340, 49341, 84)]
check_workers(pool)
```

Launch the game in `worker.game` with `worker.ksp_args()` and the bridge with `worker.bridge_args(command_host)`. Set `ROS_DOMAIN_ID` to `worker.domain` for that bridge and all its consumers. Identical local TF frame names and clocks are safe only in separate graphs. `worker.load(label)` returns a fresh marker path and the process UUID. Pass that UUID as `instance=` on every later restore and require the same value from live telemetry. A marker alone does not authorize control. Never resume a timed-out request by replacing queue files. Archive the session and verify the environment before resuming a plan.

## Deployment timeline

Add `-pylonTimeline` to `-pylonExperiment` or use `worker.ksp_args(timeline=True)`.
This is independent of `-pylonContacts`. The loader writes a unique
`*_deployment.jsonl` and emits `/ksp_vessel/lab/deployment` (DeploymentEvent).
The restored fixture's UTC token, the part of the ready filename before the first
underscore, identifies the run. Correlate by runtime instance, run ID and event
sequence. A new restore of the same vessel starts a new run. No lease token is
logged. Timeline data is observational only. Never use it to grant authority.

* `initial_parts` lists the original part IDs, parents and vessels. Each
  `parts_changed` entry records a change of parent, vessel or presence, including
  changes on the detached side. Lists longer than 128 are split across entries.
  Only the original parts are followed. A missing Unity reference or empty vessel
  ID does not establish breakage, cause, or the absence of later changes.
* `separation_accepted` precedes the stock separation call. `separation_returned`
  follows its return and a session update. `separation_confirmed` or
  `separation_failed` records the operation result. A return alone cannot establish
  physical separation. Verify the receipt and part tree.
* `lease_acquired` and `lease_released` refer to accepted ownership changes and
  explicit releases. `first_batch` marks the first accepted batch after acquisition.
  It does not measure motor output. A snapshot can observe control later.
* `physics_step` is the FixedUpdate counter at observation. `universal_time` is KSP
  UT in seconds, `realtime` is the Unity process clock in seconds. Parts are sampled
  in FixedUpdate. Several events can share a tick. For each cut, compare the
  operation ID, controller ID and sequence, then check the first changed tree
  against the resulting craft. Do not infer sub-tick order from equal timestamps.

The event's immutable identity belongs to the observation. The transport can
retry through the next epoch of that same active vessel. The bridge checks both
identities and deduplicates by process, run and sequence. Transient-local history
is limited to 128 events. If control or recording ends before a late collision,
the KSP journal may contain more transitions. Inspect both journals and compare
observation windows. No delivery guarantee is implied.

## Clock diagnostics and single-step control

With `--publish-clock` the bridge also publishes `/ksp_vessel/simulator/timing`
(`SimulatorTiming`). Each sample compares two accepted heartbeats in the same
live session. Match `observation_sequence` to `SimulatorState`. The factor is
the UT increment divided by the elapsed Unity real time in seconds. A fully
paused interval has a factor of zero. A sample can span more than one physics
tick or render frame. Do not interpret it as a network latency or a physics
callback duration. A gap in the publisher's counter is reported only when
`heartbeat_counter_valid` is set. This counts skipped heartbeat numbers at the
bridge and cannot establish the cause of a gap or loss on other topics.

For one command at a time, launch the isolated game with both
`-pylonExperiment -pylonStepControl` and the bridge with
`--experiment-dir /queue/PyLoNLab --publish-clock`. Use only one writer for
commands and experiment requests. Use a steady clock for the client deadline.

1. Load a sandbox fixture and verify the original active vessel, fresh telemetry
   and lease at normal speed. Send `PAUSE` through the experiment service. Wait
   for a paused heartbeat with control available and a matching snapshot. KSP's
   pause menu, time warp and an active step are incompatible with a new request.
2. Send a `StepBatch` to `/ksp_vessel/lab/step/batch`. Copy the instance, epoch,
   generation and `realtime_since_startup` into the request's identity fields
   and `observed_realtime`. Set `target_step` to `physics_step + 1`. The sample
   must be at most 250 ms old on receipt by the game. Include the owned
   `ControlBatch` with a new sequence, a lease renewal of 0.3–10 s and at least
   one output. Output watchdogs must be 0.2–1 s. Separation is forbidden.
3. Wait for a matching `/ksp_vessel/lab/step/result` (`StepResult`). Check the
   session, vessel, controller, sequence, before and target counters and UT.
   `dispatched` means PyLoN staged the batch before advancing. `completed` also
   requires the requested one-tick increment, increasing UT, the same lease and
   a completion check within 180 ms. The loader temporarily limits Unity
   catch-up to one fixed interval and restores the previous cap. The actual
   counters remain authoritative.
4. Confirm the paused state again and inspect actuator feedback at the reported
   step before sending another request. The result cannot establish when a
   stock actuator physically responded. Stop the outputs, release the lease
   and verify `RESUME` on exit. Pausing does not suspend expiry.

A rejection such as `not_next_step`, `stale_observation` or `batch_rejected`
does not release a tick. On `lost_lease`, `wall_timeout` or `step_mismatch` a
command may already have run. Invalid identities, malformed requests, a
disabled interface or lost UDP packets may produce no result. Stop on a
missing or mismatched receipt, check the simulator and re-establish the
session before proceeding. Never retry blindly or combine a pending batch
with `ADVANCE`, `RESUME` or a second control source.

## Rigidbody diagnostics

The structure stream records `rigidbody_status` entries when a physical root
is present. For `sleeping` and `kinematic`, `value` is the number of unique
Unity rigidbodies reporting that flag and `limit` is the total body count.
Both flags may be true for the same body. The corresponding `root_sleeping`
and `root_kinematic` keys give the root's individual flags with a limit of one.
All four rows carry the root part ID. Vector fields are unused.
`pylon_bridge.laboratory.rigidbody_status(state)` returns the counts and
root flags, or `None` if the data is absent. Missing data never means zero.
These read-only observations do not wake bodies or change constraints.
Use the fixed-step wheel log and controller telemetry for support checks.

## Session change ordering

A generation change now triggers a heartbeat without waiting for the next
normal 100 ms interval. On a separation PyLoN first observes the new session
and releases the old lease. The publisher attempts the announcement before
the separation receipt and again checks its generation before the structure
sample. The normal interval still applies to retries within the same
generation. UDP delivery or ordering is never guaranteed. Earlier data
packets cannot open a session. The bridge still requires a matching session
heartbeat, and a new lease requires the controller's own target checks.
