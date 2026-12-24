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
        [Serializable] sealed class Packet
        {
            public string type, vesselId;
            public int version = 1;
            public long physicsStep;
            public double universalTime;
            public string[] rows;
        }
        public void Add(string row) { entries.Add(row); }
        public void Flush(Vessel v, double ut, string contact = null)
        {
            var packet = new Packet { type = contact == null ? "pylon_structure" : "pylon_contact",
                vesselId = v.id.ToString("N"), physicsStep = PyLoNSessionPublisher.Step,
                universalTime = ut, rows = contact == null ? entries.ToArray() : new[]{contact} };
            if (contact == null) entries.Clear();
            try
            {
                if (v != FlightGlobals.ActiveVessel) return;
                var bytes = TelemetryPacketCodec.Encode(JsonUtility.ToJson(packet));
                if (bytes.Length > 60000) throw new InvalidOperationException("oversized lab packet");
                client.Send(bytes, bytes.Length, RuntimeSettings.StateHost, RuntimeSettings.StatePort);
            }
            catch (Exception e)
            {
                if (!warned) Debug.LogWarning("[PyLoN] Lab stream: " + e.Message);
                warned = true;
            }
        }
        public void Dispose() { client.Close(); }
    }
}
