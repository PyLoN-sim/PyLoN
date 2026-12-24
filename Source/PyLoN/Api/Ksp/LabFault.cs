using System;
using System.IO;
using System.Globalization;

namespace PyLoN
{
    // Fixture-side attenuation after decoding: never increases outputs or alters a lease.
    internal static class LabFault
    {
        static Vessel subject;
        static string kind;
        static uint part;
        static double from, until;
        static float scale;
        internal static void Clear() { subject = null; }
        internal static void Arm(Vessel v, string path)
        {
            Clear();
            if (!File.Exists(path)) return;
            var fields = File.ReadAllText(path).Trim().Split(',');
            double delay, duration;
            var inv = CultureInfo.InvariantCulture;
            if (fields.Length != 6 || fields[0] != v.id.ToString("N") ||
                (fields[1] != "engine" && fields[1] != "wheel" && fields[1] != "lidar") ||
                !uint.TryParse(fields[2], out part) || part == 0 ||
                !double.TryParse(fields[3], NumberStyles.Float, inv, out delay) || !(delay >= 0 && delay < 600) ||
                !double.TryParse(fields[4], NumberStyles.Float, inv, out duration) || !(duration > 0 && duration <= 600) ||
                !float.TryParse(fields[5], NumberStyles.Float, inv, out scale) || !(scale >= 0 && scale <= 1) ||
                (fields[1] == "lidar" && scale != 0))
                throw new InvalidDataException("Invalid lab fault");
            kind = fields[1];
            from = Planetarium.GetUniversalTime() + delay;
            until = from + duration;
            subject = v;
        }
        internal static float Gain(Part target, string channel)
        {
            if (subject == null || target == null || target.vessel != subject ||
                target.persistentId != part || kind != channel || FlightGlobals.ActiveVessel != subject) return 1f;
            double t = Planetarium.GetUniversalTime();
            return t >= from && t < until ? scale : 1f;
        }
    }
}
