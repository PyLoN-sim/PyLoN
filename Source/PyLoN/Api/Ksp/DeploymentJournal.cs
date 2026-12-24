using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Sockets;
using System.Text;
using UnityEngine;

namespace PyLoN
{
    // Optional main-thread observer for a single restored PyLoNLab fixture.
    // Keep references to the original parts, including the detached side.
    // Losing a reference does not by itself imply destruction or a cause.
    internal sealed class DeploymentJournal
    {
        sealed class Change
        {
            public uint part, previousParent, parent;
            public string previousVesselId, vesselId;
            public bool present;
        }

        sealed class Tracked
        {
            public Part Source;
            public uint PartId, Parent;
            public Guid Owner;
            public bool Present;
        }

        sealed class Delivery
        {
            public string Json;
            public float Due;
            public int Remaining = 3;
        }

        static DeploymentJournal active;
        readonly List<Tracked> tracked = new List<Tracked>();
        readonly List<Change> delta = new List<Change>();
        readonly List<Delivery> pending = new List<Delivery>();
        readonly string run;
        readonly Vessel original;
        readonly StreamWriter output;
        readonly UdpClient socket;
        bool warned;
        bool first = true;
        long sequence;

        DeploymentJournal(Vessel v, string prefix, string token)
        {
            original = v;
            run = token;
            foreach (var p in v.parts)
                if (p != null) tracked.Add(new Tracked { Source = p, PartId = p.persistentId });
            output = new StreamWriter(new FileStream(prefix + "_deployment.jsonl", FileMode.CreateNew,
                FileAccess.Write, FileShare.Read), new UTF8Encoding(false));
            try { socket = new UdpClient(); }
            catch { output.Dispose(); throw; }
        }

        internal static void Open(Vessel v, string prefix, string token)
        {
            if (active != null) throw new InvalidOperationException("A deployment journal is already open");
            active = new DeploymentJournal(v, prefix, token);
            try { active.Inspect(true); }
            catch { Close(); throw; }
        }

        internal static void Close()
        {
            var previous = active;
            active = null;
            if (previous == null) return;
            try { previous.output.Dispose(); }
            catch (Exception e) { previous.Warn(e.Message); }
            finally { previous.socket.Close(); }
        }

        // Never let a full disk, invalid sample or transport failure change
        // command acceptance, the lease, or the outcome of a separation.
        internal static void Mark(string kind, string controller, long command, string operation = "")
        {
            var journal = active;
            if (journal == null || journal.original != FlightGlobals.ActiveVessel) return;
            try
            {
                if (kind == "first_batch")
                {
                    if (!journal.first) return;
                    journal.first = false;
                }
                else if (kind == "lease_acquired") journal.first = true;
                journal.Write(kind, controller, command, operation);
            }
            catch (Exception e) { journal.Warn(e.Message); }
        }

        internal static void Sample()
        {
            var journal = active;
            if (journal == null) return;
            try
            {
                journal.Inspect(false);
                journal.Send();
            }
            catch (Exception e) { journal.Warn(e.Message); }
        }

        void Warn(string reason)
        {
            if (warned) return;
            Debug.LogWarning("[PyLoNLab] Deployment journal: " + reason);
            warned = true;
        }

        static string Id(Guid id) { return id == Guid.Empty ? "" : id.ToString("N"); }

        void Inspect(bool initial)
        {
            var kind = initial ? "initial_parts" : "parts_changed";
            delta.Clear();
            foreach (var row in tracked)
            {
                var p = row.Source;
                bool present = p != null;
                uint parent = present && p.parent != null ? p.parent.persistentId : 0u;
                Guid owner = present && p.vessel != null ? p.vessel.id : Guid.Empty;
                if (!initial && present == row.Present && parent == row.Parent && owner == row.Owner) continue;
                delta.Add(new Change {
                    part = row.PartId, previousParent = row.Parent, parent = parent,
                    previousVesselId = Id(row.Owner), vesselId = Id(owner), present = present
                });
                row.Present = present;
                row.Parent = parent;
                row.Owner = owner;
                if (delta.Count == 128)
                {
                    Write(kind, "", 0, "", delta.ToArray());
                    delta.Clear();
                }
            }
            if (delta.Count > 0) Write(kind, "", 0, "", delta.ToArray());
        }

        void Write(string kind, string controller, long command, string operation, Change[] parts = null)
        {
            // The Unity serializer in KSP can silently omit nested arrays of
            // user-defined objects. The exact same document goes to disk and UDP.
            var b = new StringBuilder(512 + 180 * (parts == null ? 0 : parts.Length));
            b.Append('{');
            JsonPacketWriter.AppendString(b, "runId", run, true);
            JsonPacketWriter.AppendString(b, "kind", kind);
            JsonPacketWriter.AppendString(b, "instance", RuntimeSession.InstanceId);
            JsonPacketWriter.AppendString(b, "epoch", RuntimeSession.Epoch);
            JsonPacketWriter.AppendString(b, "observer", RuntimeSession.VesselId);
            JsonPacketWriter.AppendString(b, "controllerId", controller);
            JsonPacketWriter.AppendString(b, "operationId", operation);
            JsonPacketWriter.AppendNumber(b, "generation", RuntimeSession.Generation);
            JsonPacketWriter.AppendNumber(b, "eventSequence", ++sequence);
            JsonPacketWriter.AppendNumber(b, "physicsStep", PyLoNSessionPublisher.Step);
            JsonPacketWriter.AppendNumber(b, "commandSequence", command);
            JsonPacketWriter.AppendNumber(b, "universalTime", Planetarium.GetUniversalTime());
            JsonPacketWriter.AppendNumber(b, "realtime", (double)Time.realtimeSinceStartup);
            JsonPacketWriter.Prefix(b, "changes", false);
            b.Append('[');
            if (parts != null)
            {
                for (int i = 0; i < parts.Length; i++)
                {
                    var p = parts[i];
                    if (i > 0) b.Append(',');
                    b.Append('{');
                    JsonPacketWriter.Prefix(b, "part", true);
                    b.Append(p.part.ToString(System.Globalization.CultureInfo.InvariantCulture));
                    JsonPacketWriter.AppendNumber(b, "previousParent", (long)p.previousParent);
                    JsonPacketWriter.AppendNumber(b, "parent", (long)p.parent);
                    JsonPacketWriter.AppendString(b, "previousVesselId", p.previousVesselId);
                    JsonPacketWriter.AppendString(b, "vesselId", p.vesselId);
                    JsonPacketWriter.AppendBoolean(b, "present", p.present);
                    b.Append('}');
                }
            }
            string json = b.Append("]}").ToString();
            output.WriteLine(json);
            output.Flush();
            if (pending.Count >= 128) { Warn("delivery buffer full"); return; }
            pending.Add(new Delivery { Json = json });
        }

        // The outer envelope belongs to the active delivery session. Each
        // immutable event keeps its own epoch, generation and measurement time.
        void Send()
        {
            if (pending.Count == 0 || original == null || original != FlightGlobals.ActiveVessel) return;
            float now = Time.realtimeSinceStartup;
            for (int i = 0; i < pending.Count;)
            {
                var item = pending[i];
                if (item.Due > now) { i++; continue; }
                item.Due = now + .18f;
                if (--item.Remaining == 0) pending.RemoveAt(i);
                else i++;
                string packet = "{\"type\":\"pylon_deployment\",\"version\":1,\"vesselId\":\"" +
                    original.id.ToString("N") + "\",\"event\":" + item.Json + "}";
                byte[] bytes = TelemetryPacketCodec.Encode(packet);
                if (bytes.Length > 60000) { Warn("oversize event"); continue; }
                socket.Send(bytes, bytes.Length, RuntimeSettings.StateHost, RuntimeSettings.StatePort);
            }
        }
    }
}
