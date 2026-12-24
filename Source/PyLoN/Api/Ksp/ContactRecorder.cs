// Read-only observers for the dedicated -pylonContacts benchmark copy. No
// collider, mass, force, time step, actuator or collision mask is changed.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using UnityEngine;

namespace PyLoN
{
    public sealed class PartContactProbe : MonoBehaviour
    {
        internal Part Part;
        internal ContactRecorder Recorder;

        void Report(Collision c, string phase)
        {
            if (Recorder != null && Part != null && c != null)
                Recorder.Hit(Part, c.collider, phase, c.relativeVelocity.magnitude, c.contactCount, c);
        }

        void OnCollisionEnter(Collision c) { Report(c, "enter"); }
        void OnCollisionStay(Collision c) { Report(c, "stay"); }
        void OnCollisionExit(Collision c) { Report(c, "exit"); }
    }

    // Probe rigid-body contacts AND the ground-hit collider of each KSP wheel.
    // A WheelCollider may contact a solid via a raycast without an enter event.
    internal sealed class ContactRecorder
    {
        readonly Vessel original;
        readonly HashSet<Part> parts;
        readonly List<ModuleWheelBase> wheels = new List<ModuleWheelBase>();
        // WheelCollider rays do not produce a Unity Collision object.
        readonly Dictionary<ModuleWheelBase, Collider> wheelPeers =
            new Dictionary<ModuleWheelBase, Collider>();
        readonly List<PartContactProbe> probes = new List<PartContactProbe>();
        readonly StreamWriter events, motion;
        readonly StructureLog structure;

        bool closed;
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

        static StreamWriter Open(string file)
        {
            return new StreamWriter(new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.Read));
        }

        internal ContactRecorder(Vessel v, string prefix)
        {
            original = v;
            structure = new StructureLog(prefix);
            parts = new HashSet<Part>(v.parts);
            events = Open(prefix + "_contacts.tsv");
            motion = Open(prefix + "_wheels.tsv");
            events.WriteLine("ut\tphase\tpart\tpeer\tretained\tpeer_retained\trelative_mps\tcontacts\tvessel\tpeer_vessel\tkind\tx\ty\tz\tnx\tny\tnz\timpulse_Ns\tstep");
            motion.WriteLine("ut\tpart\tretained\tforward_m\tleft_m\tup_m\tgrounded\thit_part");
            foreach (Part p in parts)
            {
                var probe = p.gameObject.AddComponent<PartContactProbe>();
                probe.Part = p;
                probe.Recorder = this;
                probes.Add(probe);
                var wheel = p.FindModuleImplementing<ModuleWheelBase>();
                if (wheel != null) wheels.Add(wheel);
            }
        }

        internal void Hit(Part p, Collider collider, string phase, float speed, int count,
                          Collision collision = null, Vector3 point = default(Vector3),
                          Vector3 normal = default(Vector3), bool initialRay = false)
        {
            if (closed || original == null || collider == null || !parts.Contains(p)) return;
            var other = collider.GetComponentInParent<Part>();
            if (other == p) return;
            if (collision != null && count > 0)
            {
                var hit = collision.GetContact(0);
                point = hit.point;
                normal = hit.normal;
            }
            var frame = original.ReferenceTransform;
            if (frame == null) return;
            var pos = count > 0 ? FrameConversions.WorldToBody(frame, point - (Vector3)original.CurrentCoM) : Vector3.zero;
            var n = FrameConversions.WorldToBody(frame, normal);
            var kind = other == null ? "environment" : parts.Contains(other) ? "original_part" : "external_part";
            string row = string.Format(Inv, "{0:R}\t{1}\t{2}\t{3}\t{4}\t{5}\t{6:R}\t{7}\t{8:N}\t{9:N}\t{10}\t{11:R}\t{12:R}\t{13:R}\t{14:R}\t{15:R}\t{16:R}\t{17:R}\t{18}",
                Planetarium.GetUniversalTime(), phase, p.persistentId, other == null ? 0u : other.persistentId,
                original.parts.Contains(p) ? 1 : 0, other != null && original.parts.Contains(other) ? 1 : 0,
                speed, count, p.vessel?.id, other?.vessel?.id, kind, pos.x, pos.y, pos.z,
                n.x, n.y, n.z, collision == null ? 0 : collision.impulse.magnitude * 1000, PyLoNSessionPublisher.Step);
            events.WriteLine(row);
            if (phase != "stay" || other != null)
                structure.Live.Flush(original, Planetarium.GetUniversalTime(), row,
                    phase == "enter" || phase == "exit" || phase == "wheel_exit" || initialRay);
        }

        internal void Sample()
        {
            if (closed || original == null || !HighLogic.LoadedSceneIsFlight ||
                !FlightGlobals.ready || original.packed || original.ReferenceTransform == null) return;
            Transform r = original.ReferenceTransform;
            double ut = Planetarium.GetUniversalTime();
            structure.Live.RetryContacts(original);
            structure.Sample(original, ut);
            foreach (var w in wheels)
            {
                if (w == null || w.part == null || w.Wheel == null || w.Wheel.currentState == null) continue;
                var p = w.part;
                var state = w.Wheel.currentState;
                var collider = state.grounded ? state.hit.collider : null;
                var peer = collider == null ? null : collider.GetComponentInParent<Part>();
                Collider previous;
                wheelPeers.TryGetValue(w, out previous);
                if (previous != collider && previous != null)
                    Hit(p, previous, "wheel_exit", 0, 0);
                if (collider != null && (peer != null || previous != collider))
                    Hit(p, collider, "wheel_hit", 0, 1, null, state.hit.point, state.hit.normal, previous != collider);
                wheelPeers[w] = collider;
                Vector3 arm = p.transform.position - (Vector3)original.CurrentCoM;
                motion.WriteLine(string.Format(Inv, "{0:R}\t{1}\t{2}\t{3:R}\t{4:R}\t{5:R}\t{6}\t{7}",
                    ut, p.persistentId, original.parts.Contains(p) ? 1 : 0,
                    Vector3.Dot(arm, r.up), Vector3.Dot(arm, -r.right), Vector3.Dot(arm, -r.forward),
                    state.grounded ? 1 : 0, peer == null ? 0u : peer.persistentId));
            }
        }

        internal void Close()
        {
            if (closed) return;
            closed = true;
            foreach (var probe in probes)
                if (probe != null) { probe.Recorder = null; UnityEngine.Object.Destroy(probe); }
            structure.Dispose();
            events.Dispose();
            motion.Dispose();
        }
    }
}
