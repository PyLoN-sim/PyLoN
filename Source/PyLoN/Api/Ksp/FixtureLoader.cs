// Optional local KSP 1.12.5 fixture loader. No network ports or flight controls.
// Only enabled in a test copy launched with -pylonExperiment and for the PyLoNLab sandbox.
using System;
using System.Collections;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using UnityEngine;

namespace PyLoN
{
    [KSPAddon(KSPAddon.Startup.MainMenu, true)]
    [DefaultExecutionOrder(2000)]
    public sealed class FixtureLoader : MonoBehaviour
    {
        const string Folder = "PyLoNLab";
        static readonly Regex Name = new Regex(@"\ALab-[A-Za-z0-9_-]{1,50}\z");
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        string directory;
        float nextCheck;
        bool busy;
        string trial;
        int partCount;
        ContactRecorder contacts;
        float recordUntil;
        string instance;

        void FixedUpdate()
        {
            if (contacts == null) return;
            if (Time.realtimeSinceStartup > recordUntil) CloseRecorder();
            else contacts.Sample();
        }

        void CloseRecorder()
        {
            if (contacts != null) contacts.Close();
            contacts = null;
        }

        void OnDestroy() { CloseRecorder(); }

        void Awake()
        {
            if (!Array.Exists(Environment.GetCommandLineArgs(), s => s == "-pylonExperiment"))
            {
                enabled = false;
                return;
            }
            directory = Path.Combine(KSPUtil.ApplicationRootPath, "PluginData", "PyLoNLab");
            Directory.CreateDirectory(directory);
            instance = RuntimeSession.InstanceId;
            DontDestroyOnLoad(gameObject);
            nextCheck = Time.realtimeSinceStartup + 3;
            Debug.Log("[PyLoNLab] Local fixture loader ready");
        }

        // Atomically consume one single-use local request. Only pre-existing
        // sandbox fixtures, never an arbitrary path, code or a remote command.
        // Let PyLoN finish both telemetry callbacks, while still allowing
        // Unity's normal scene teardown before the end of this frame.
        void LateUpdate()
        {
            if (busy || Time.realtimeSinceStartup < nextCheck) return;
            nextCheck = Time.realtimeSinceStartup + 0.2f;
            try
            {
                bool menu = HighLogic.LoadedScene == GameScenes.MAINMENU;
                bool flight = HighLogic.LoadedSceneIsFlight && FlightGlobals.ready
                    && HighLogic.SaveFolder == Folder && HighLogic.CurrentGame.Mode == Game.Modes.SANDBOX;
                if (!menu && !flight) return;
                string quit = Path.Combine(directory, "quit.request");
                if (File.Exists(quit))
                {
                    string pid = System.Diagnostics.Process.GetCurrentProcess().Id.ToString(Inv);
                    bool own = File.ReadAllText(quit).Trim() == pid &&
                        (DateTime.UtcNow - File.GetLastWriteTimeUtc(quit)).Duration().TotalSeconds < 30;
                    File.Move(quit, Path.Combine(directory, DateTime.UtcNow.Ticks + ".quit"));
                    if (own)
                    {
                        CloseRecorder();
                        UnityEngine.Application.Quit();
                        return;
                    }
                }
                if (flight && trial != null && FlightGlobals.ActiveVessel != null)
                {
                    string inspect = Path.Combine(directory, "inspect.request");
                    bool requested = File.Exists(inspect);
                    if (requested)
                        File.Move(inspect, Path.Combine(directory, trial + "_" + DateTime.UtcNow.Ticks + ".inspect"));
                    if (requested) CloseRecorder();
                    if (requested || FlightGlobals.ActiveVessel.parts.Count != partCount)
                        Survey(FlightGlobals.ActiveVessel);
                }
                if (flight && trial != null)
                {
                    string save = Path.Combine(directory, "save.request");
                    if (File.Exists(save))
                    {
                        string archiveSave = save + "." + DateTime.UtcNow.Ticks;
                        File.Move(save, archiveSave);
                        string label = File.ReadAllText(archiveSave).Trim();
                        if (!Name.IsMatch(label)) throw new InvalidDataException("Bad label");
                        GamePersistence.SaveGame(label, Folder, SaveMode.ABORT);
                    }
                }
                string request = Path.Combine(directory, "load.request");
                if (!File.Exists(request)) return;
                string token = DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffffffZ", Inv);
                string archive = Path.Combine(directory, token + ".request");
                File.Move(request, archive);
                string file = File.ReadAllText(archive).Trim();
                if (!Name.IsMatch(file) || (DateTime.UtcNow - File.GetLastWriteTimeUtc(archive)).Duration().TotalSeconds > 120)
                    throw new InvalidDataException("Invalid or stale fixture request");
                if (!File.Exists(Path.Combine(KSPUtil.ApplicationRootPath, "saves", Folder, file + ".sfs")))
                    throw new FileNotFoundException("Missing PyLoNLab fixture", file);
                HighLogic.SaveFolder = Folder;
                Game game = GamePersistence.LoadGame(file, Folder, true, false);
                if (game == null || game.Mode != Game.Modes.SANDBOX || game.startScene != GameScenes.FLIGHT)
                    throw new InvalidDataException("Expected a PyLoNLab sandbox flight");
                busy = true;
                CloseRecorder();
                trial = token + "_" + file;
                Debug.Log("[PyLoNLab] Loading " + trial);
                if (menu) HighLogic.CurrentGame = game;
                game.Start();
                StartCoroutine(WaitForPhysics(file));
            }
            catch (Exception e)
            {
                busy = false;
                Debug.LogError("[PyLoNLab] " + e);
            }
        }

        IEnumerator WaitForPhysics(string file)
        {
            yield return new WaitForSecondsRealtime(2);
            float deadline = Time.realtimeSinceStartup + 40;
            while (!HighLogic.LoadedSceneIsFlight || !FlightGlobals.ready ||
                   FlightGlobals.ActiveVessel == null || FlightGlobals.ActiveVessel.packed)
            {
                if (Time.realtimeSinceStartup > deadline)
                {
                    Debug.LogError("[PyLoNLab] Timeout restoring " + trial);
                    busy = false;
                    yield break;
                }
                yield return null;
            }
            yield return new WaitForSecondsRealtime(1.2f);
            var v = FlightGlobals.ActiveVessel;
            var init = Path.Combine(KSPUtil.ApplicationRootPath, "saves", Folder, file + ".initial");
            if (File.Exists(init))
            {
                // Before any controller joins: a bounded sandbox initial condition, never a flight input.
                var fields = File.ReadAllText(init).Trim().Split(',');
                double h, east, north;
                if (fields.Length != 4 || fields[0] != v.id.ToString("N") || !v.Landed ||
                    !double.TryParse(fields[1], NumberStyles.Float, Inv, out h) || !(h >= 55 && h <= 500) ||
                    !double.TryParse(fields[2], NumberStyles.Float, Inv, out east) || !(Math.Abs(east) <= 10) ||
                    !double.TryParse(fields[3], NumberStyles.Float, Inv, out north) || !(Math.Abs(north) <= 10))
                {
                    Debug.LogError("[PyLoNLab] Invalid flight initialization " + trial);
                    busy = false;
                    yield break;
                }
                var origin = v.GetWorldPos3D();
                var up = v.upAxis;
                var velocity = v.east * east + v.north * north - v.srf_velocity;
                v.Landed = false;
                v.situation = Vessel.Situations.FLYING;
                v.SetPosition(origin + h * up);
                v.ChangeWorldVelocity(velocity);
                yield return new WaitForFixedUpdate();
                yield return new WaitForFixedUpdate();
                TerrainReference(v, Path.Combine(directory, trial + "_terrain.tsv"));
            }
            busy = false;
            recordUntil = Time.realtimeSinceStartup + 600;
            if (Array.Exists(Environment.GetCommandLineArgs(), s => s == "-pylonContacts"))
                contacts = new ContactRecorder(FlightGlobals.ActiveVessel, Path.Combine(directory, trial));
            Survey(FlightGlobals.ActiveVessel);
            File.WriteAllText(Path.Combine(directory, trial + ".ready"), instance);
            Debug.Log("[PyLoNLab] Ready " + trial);
        }

        // Evaluator-only terrain reference, isolated from ROS control.
        static void TerrainReference(Vessel v, string path)
        {
            const int mask = Physics.DefaultRaycastLayers &
                ~((1 << 5) | (1 << 10) | (1 << 12) | (1 << 13) | (1 << 16) | (1 << 20));
            Vector3 origin = v.CurrentCoM, east = v.east, north = v.north, up = v.upAxis;
            using (var writer = new StreamWriter(new FileStream(path, FileMode.CreateNew)))
            {
                writer.WriteLine("east\tnorth\tasl\tlat0\tlon0");
                for (int y=-90;y<=90;y+=2)
                for (int x=-90;x<=90;x+=2)
                {
                    RaycastHit hit;
                    if (Physics.Raycast(origin + east*x + north*y - 4*up, -up, out hit, 700, mask, QueryTriggerInteraction.Ignore)
                        && hit.collider.GetComponentInParent<Part>() == null)
                        writer.WriteLine(string.Format(Inv,"{0}\t{1}\t{2:R}\t{3:R}\t{4:R}",x,y,
                            v.altitude-4-hit.distance,v.latitude,v.longitude));
                }
            }
        }

        void Survey(Vessel v)
        {
            partCount = v.parts.Count;
            Transform r = v.ReferenceTransform;
            var text = new StringBuilder("vessel_id,ut,part,parent,name,x_m,y_m,z_m,mass_kg,mono_units,runtime_instance\n");
            foreach (Part p in v.parts)
            {
                Vector3 arm = p.transform.position - (Vector3)v.CurrentCoM;
                double mono = 0;
                foreach (PartResource fuel in p.Resources)
                    if (fuel.resourceName == "MonoPropellant") mono += fuel.amount;
                text.AppendFormat(Inv, "{0:N},{1:R},{2},{3},{4},{5:R},{6:R},{7:R},{8:R},{9:R},{10}\n",
                    v.id, Planetarium.GetUniversalTime(), p.persistentId,
                    p.parent == null ? 0u : p.parent.persistentId, p.partInfo.name,
                    Vector3.Dot(arm, r.up), Vector3.Dot(arm, -r.right), Vector3.Dot(arm, -r.forward),
                    1000.0 * (p.mass + p.GetResourceMass()), mono, instance);
            }
            string filename = trial + "_" + DateTime.UtcNow.Ticks + ".csv";
            string path = Path.Combine(directory, filename);
            File.WriteAllText(path + ".tmp", text.ToString());
            File.Move(path + ".tmp", path);
        }
    }
}

