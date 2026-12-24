using System;
using UnityEngine;

namespace PyLoN
{
    // An application-level barrier, not a second physics engine. No queue of
    // future commands. Only a fresh owner may release the next paused step.
    public sealed partial class FixtureLoader
    {
        [Serializable] sealed class StepReceipt
        {
            public string type = "pylon_step_result";
            public int version = 1;
            public string vesselId, controllerId, reason;
            public long sequence, targetStep, beforeStep, physicsStep;
            public double beforeTime, universalTime, elapsedWallSec;
            public bool dispatched, completed;
        }

        static FixtureLoader stepOwner;
        Vessel stepVessel;
        StepReceipt pulse;
        PyLoNVehicleManager driver;
        PyLoNCommandEnvelope acceptedIdentity;
        string pulseLease;
        float stepStart;
        float originalCap;

        internal static void TryStep(PyLoNVehicleManager manager, PyLoNControlBatch batch,
                                     PyLoNCommandEnvelope session)
        {
            var lab = stepOwner;
            if (lab == null || lab.busy || lab.trial == null || !HighLogic.LoadedSceneIsFlight ||
                !FlightGlobals.ready || HighLogic.SaveFolder != Folder ||
                HighLogic.CurrentGame.Mode != Game.Modes.SANDBOX || lab.stepVessel == null ||
                lab.stepVessel != FlightGlobals.ActiveVessel || batch.vesselId != RuntimeSession.VesselId ||
                batch.sequence < 1 || batch.targetStep < 1 || string.IsNullOrEmpty(batch.controllerId)) return;
            lab.StartStep(manager, batch, session);
        }

        static string CheckPulse(PyLoNControlBatch b, long before, double now)
        {
            if (b.targetStep != before + 1) return "not_next_step";
            double age = now - b.observedRealtime;
            if (!(b.observedRealtime > 0 && age >= 0 && age <= .25)) return "stale_observation";
            if (b.hasSeparation || !b.renewLease || !(b.leaseDurationSeconds >= .3) ||
                (!b.hasFlight && b.engines.Length + b.motors.Length + b.wheels.Length + b.rcs.Length == 0))
                return "invalid_step_batch";
            if (b.hasFlight && (b.flight == null || !(b.flight.timeoutSeconds >= .2))) return "short_timeout";
            foreach (var group in new[] { b.engines, b.wheels, b.rcs })
                foreach (var item in group)
                    if (item == null || !(item.timeoutSeconds >= .2)) return "short_timeout";
            foreach (var m in b.motors)
                if (m == null || !(m.timeoutSeconds >= .2)) return "short_timeout";
            return null;
        }

        void StartStep(PyLoNVehicleManager manager, PyLoNControlBatch b, PyLoNCommandEnvelope session)
        {
            float now = Time.realtimeSinceStartup;
            var r = new StepReceipt {
                vesselId = b.vesselId, controllerId = b.controllerId, sequence = b.sequence,
                targetStep = b.targetStep, beforeStep = PyLoNSessionPublisher.Step,
                beforeTime = Planetarium.GetUniversalTime()
            };
            string reason = !frozen || remaining != 0 || pulse != null || FlightDriver.Pause ||
                TimeWarp.CurrentRate != 1f || Time.timeScale != 0f ? "not_frozen" :
                CheckPulse(b, r.beforeStep, now);
            if (reason == null && !manager.ApplyControlBatch(b)) reason = "batch_rejected";
            if (reason != null)
            {
                r.physicsStep = r.beforeStep;
                r.universalTime = r.beforeTime;
                r.reason = reason;
                manager.SendStepResult(JsonUtility.ToJson(r));
                return;
            }

            // Stage the batch in Update, prior to the next physics callback.
            // Cap catch-up to one fixed tick, then restore the user's original
            // cap even if the scene goes away or time does not advance.
            stepStart = now;
            driver = manager;
            acceptedIdentity = session;
            pulseLease = b.leaseId;
            pulse = r;
            r.dispatched = true;
            originalCap = Time.maximumDeltaTime;
            Time.maximumDeltaTime = Time.fixedDeltaTime;
            remaining = 1;
            Time.timeScale = 1f;
        }

        void ObserveStep()
        {
            var r = pulse;
            double elapsed = Time.realtimeSinceStartup - stepStart;
            bool same = driver != null && stepVessel != null && stepVessel == FlightGlobals.ActiveVessel &&
                RuntimeSession.Accept(acceptedIdentity);
            bool owned = same && driver.OwnsStep(r.controllerId, pulseLease);
            if (owned && remaining > 0 && elapsed < .18 && !FlightDriver.Pause && Time.timeScale == 1f) return;
            remaining = 0;
            if (!FlightDriver.Pause) Time.timeScale = 0f;
            var sender = driver;
            RestoreStepCap();
            if (!same) return;  // Never emit a result under another session.
            r.physicsStep = PyLoNSessionPublisher.Step;
            r.universalTime = Planetarium.GetUniversalTime();
            r.elapsedWallSec = elapsed;
            r.completed = owned && !FlightDriver.Pause && elapsed < .18 &&
                r.targetStep == r.physicsStep && r.universalTime > r.beforeTime;
            r.reason = r.completed ? "advanced" : !owned ? "lost_lease" :
                elapsed >= .18 ? "wall_timeout" : "step_mismatch";
            sender.SendStepResult(JsonUtility.ToJson(r));
        }

        void RestoreStepCap()
        {
            if (pulse == null) return;
            Time.maximumDeltaTime = originalCap;
            pulse = null;
            driver = null;
            acceptedIdentity = null;
            pulseLease = null;
        }
    }

    public sealed partial class PyLoNVehicleManager
    {
        internal bool OwnsStep(string controllerId, string leaseId)
        {
            return control != null && control.Authority.Owns(controllerId, leaseId)
                && control.Authority.ExpiresAt > Time.realtimeSinceStartup;
        }

        internal void SendStepResult(string json) { Send(json); }
    }
}
