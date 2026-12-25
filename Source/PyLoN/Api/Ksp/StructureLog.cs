using System;
using System.IO;
using System.Globalization;
using System.Collections.Generic;
using UnityEngine;

namespace PyLoN
{
    // Local evaluation stream. Never feeds guidance or command allocation.
    internal sealed class StructureLog : IDisposable
    {
        readonly StreamWriter stream;
        internal readonly LabStream Live = new LabStream();
        double next;
        long generation = -1;
        Transform frame;
        Vector3 com;
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        public StructureLog(string prefix)
        {
            stream = new StreamWriter(new FileStream(prefix + "_structure.tsv", FileMode.CreateNew, FileAccess.Write, FileShare.Read));
            stream.WriteLine("ut\tstep\tgeneration\tvessel\tkind\tpart\tparent\tkey\tx\ty\tz\ta\tb\tc\tvalue\tlimit");
        }
        Vector3 B(Vector3 v) { return FrameConversions.WorldToBody(frame, v); }

        internal void Sample(Vessel v, double ut)
        {
            if (ut < next && generation == RuntimeSession.Generation) return;
            RuntimeSession.Observe();
            if (v == FlightGlobals.ActiveVessel) PyLoNSessionPublisher.AnnounceTransition();
            next = ut + 0.1;
            generation = RuntimeSession.Generation;
            frame = v.ReferenceTransform;
            com = v.CurrentCoM;
            var prefix = string.Format(Inv, "{0:R}\t{1}\t{2}\t{3:N}\t", ut, PyLoNSessionPublisher.Step, generation, v.id);
            var inertia = new double[3,3];
            var seen = new HashSet<Rigidbody>();
            int sleeping = 0, kinematic = 0;
            void Row(Part p, string kind, string key, Vector3 pos, Vector3 dir, double value, double limit)
            {
                stream.Write(prefix);
                string row = string.Format(Inv, "{0}\t{1}\t{2}\t{3}\t{4:R}\t{5:R}\t{6:R}\t{7:R}\t{8:R}\t{9:R}\t{10:R}\t{11:R}",
                    kind, p.persistentId, p.parent == null ? 0u : p.parent.persistentId, key,
                    pos.x, pos.y, pos.z, dir.x, dir.y, dir.z, value, limit);
                stream.WriteLine(row);
                Live.Add(row);
            }
            Row(v.rootPart, "com", "root", B(com-v.rootPart.transform.position), Vector3.zero, v.GetTotalMass()*1000, 0);
            foreach (var p in v.parts)
            {
                var arm = B(p.transform.position-com);
                Row(p, "part", p.partInfo.name, arm, Vector3.zero, (p.mass+p.GetResourceMass())*1000, 0);
                foreach (PartResource f in p.Resources) Row(p, "resource", f.resourceName, arm, Vector3.zero, f.amount, f.maxAmount);
                var rb = p.rb;
                if (rb != null && seen.Add(rb))
                {
                    // Observation only. Never wake a body or change its constraints.
                    if (rb.IsSleeping()) sleeping++;
                    if (rb.isKinematic) kinematic++;
                    var r = B(rb.worldCenterOfMass-com);
                    var q = rb.rotation * rb.inertiaTensorRotation;
                    var axes = new[]{B(q*Vector3.right), B(q*Vector3.up), B(q*Vector3.forward)};
                    for (int i=0;i<3;i++) for (int j=0;j<3;j++)
                    {
                        double val = rb.mass*((i==j ? r.sqrMagnitude : 0)-r[i]*r[j]);
                        for (int k=0;k<3;k++) val += axes[k][i]*axes[k][j]*rb.inertiaTensor[k];
                        inertia[i,j] += 1000*val;
                    }
                }
                foreach (PartModule mod in p.Modules)
                {
                    var wheel = mod as ModuleWheelBase;
                    if (wheel != null && wheel.Wheel != null && wheel.Wheel.currentState != null &&
                        wheel.Wheel.currentState.grounded)
                    {
                        var hit = wheel.Wheel.currentState.hit;
                        if (hit.collider != null)
                        {
                            var peer = hit.collider.GetComponentInParent<Part>();
                            Row(p, "wheel_contact", peer == null ? "0" : peer.persistentId.ToString(Inv),
                                B(hit.point - com), B(hit.normal), 1000 * hit.force, 0);
                        }
                    }
                    var e = mod as ModuleEngines;
                    if (e != null && e.thrustTransforms != null)
                    {
                        int n = e.thrustTransforms.Count;
                        for (int i=0;i<n;i++)
                        {
                            var t = e.thrustTransforms[i];
                            if (t != null) Row(p, "engine", PyLoNActuatorNames.ModuleIndex(p, e).ToString(Inv) + "/" + i.ToString(Inv), B(t.position-com), B(-t.forward), 1000*e.GetCurrentThrust()/n, 1000*e.GetMaxThrust()/n);
                        }
                    }
                    var m = mod as ModuleRCS;
                    if (m != null && m.thrusterTransforms != null)
                    for (int i=0;i<m.thrusterTransforms.Count;i++)
                    {
                        var t = m.thrusterTransforms[i];
                        var force = m.thrustForces != null && i<m.thrustForces.Length ? Mathf.Abs(m.thrustForces[i])*1000 : 0;
                        if (t != null) Row(p, "rcs", PyLoNActuatorNames.ModuleIndex(p, m).ToString(Inv) + "/" + i.ToString(Inv), B(t.position-com), B(m.useZaxis ? -t.forward : -t.up), force, m.thrusterPower*1000);
                    }
                }
            }
            for (int i=0;i<3;i++) Row(v.rootPart, "inertia", i.ToString(), new Vector3((float)inertia[i,0], (float)inertia[i,1], (float)inertia[i,2]), Vector3.zero, seen.Count, 0);
            var root = v.rootPart.rb;
            if (root != null && seen.Contains(root))
            {
                Row(v.rootPart, "rigidbody_status", "sleeping", Vector3.zero, Vector3.zero, sleeping, seen.Count);
                Row(v.rootPart, "rigidbody_status", "kinematic", Vector3.zero, Vector3.zero, kinematic, seen.Count);
                Row(v.rootPart, "rigidbody_status", "root_sleeping", Vector3.zero, Vector3.zero, root.IsSleeping() ? 1 : 0, 1);
                Row(v.rootPart, "rigidbody_status", "root_kinematic", Vector3.zero, Vector3.zero, root.isKinematic ? 1 : 0, 1);
            }
            stream.Flush();
            Live.Flush(v, ut);
        }
        public void Dispose() { stream.Dispose(); Live.Dispose(); }
    }
}
