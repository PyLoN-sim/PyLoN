using System;
using System.Net.Sockets;
using System.Collections.Generic;
using UnityEngine;

namespace PyLoN
{
    // Opt-in laboratory stream. Disk journals remain complete if UDP loses a packet.
    internal sealed class LabStream : IDisposable
    {
        readonly UdpClient client = new UdpClient();
        readonly List<string> entries = new List<string>();
        bool warned;
        static long nextContact;
        const int MaxPending = 128;
        sealed class Retry
        {
            public string Epoch;
            public byte[] Bytes;
            public float Due;
            public int Remaining;
        }
        readonly List<Retry> pending = new List<Retry>();

        // Preserve the original UT, step and session. Wait past a heartbeat
        // boundary when a contact races the first session packet after a split.
        public void RetryContacts(Vessel vessel)
        {
            if (pending.Count == 0) return;
            var now = Time.realtimeSinceStartup;
            for (int i = pending.Count - 1; i >= 0; --i)
            {
                var item = pending[i];
                if (vessel != FlightGlobals.ActiveVessel || item.Epoch != RuntimeSession.Epoch)
                {
                    pending.RemoveAt(i);
                    continue;
                }
                if (now < item.Due) continue;
                try { client.Send(item.Bytes, item.Bytes.Length, RuntimeSettings.StateHost, RuntimeSettings.StatePort); }
                catch (SocketException ex) { WarnOnce(ex.Message); }
                if (--item.Remaining == 0) pending.RemoveAt(i);
                else item.Due = now + .18f;
            }
        }

        void WarnOnce(string text)
        {
            if (!warned) Debug.LogWarning("[PyLoN] Lab stream: " + text);
            warned = true;
        }
        [Serializable] sealed class Packet
        {
            public string type, vesselId;
            public int version = 1;
            public long physicsStep, contactSequence;
            public double universalTime;
            public string[] rows;
        }
        public void Add(string row) { entries.Add(row); }
        public void Flush(Vessel v, double ut, string contact = null, bool retry = false)
        {
            var packet = new Packet { type = contact == null ? "pylon_structure" : "pylon_contact",
                vesselId = v.id.ToString("N"), physicsStep = PyLoNSessionPublisher.Step,
                contactSequence = contact == null ? 0 : ++nextContact,
                universalTime = ut, rows = contact == null ? entries.ToArray() : new[]{contact} };
            if (contact == null) entries.Clear();
            try
            {
                if (v != FlightGlobals.ActiveVessel) return;
                var bytes = TelemetryPacketCodec.Encode(JsonUtility.ToJson(packet));
                if (bytes.Length > 60000) throw new InvalidOperationException("oversized lab packet");
                if (contact != null && retry)
                {
                    if (pending.Count < MaxPending)
                        pending.Add(new Retry { Epoch = RuntimeSession.Epoch, Bytes = bytes,
                            Due = Time.realtimeSinceStartup + .15f, Remaining = 2 });
                    else WarnOnce("contact retry buffer full");
                }
                client.Send(bytes, bytes.Length, RuntimeSettings.StateHost, RuntimeSettings.StatePort);
            }
            catch (Exception e)
            {
                WarnOnce(e.Message);
            }
        }
        public void Dispose() { client.Close(); }
    }
}
