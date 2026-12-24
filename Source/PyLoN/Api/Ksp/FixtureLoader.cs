// Optional local KSP 1.12.5 fixture loader. Flight controls retain normal lease checks.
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
    public sealed partial class FixtureLoader : MonoBehaviour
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
        bool tracing;
        float recordUntil;
        string instance;
        bool frozen;
        int remaining;

        void ReleaseTime()
        {
            RestoreStepCap();
            if (frozen && !FlightDriver.Pause && Time.timeScale == 0f) Time.timeScale = 1f;
            remaining = 0;
            frozen = false;
        }

        void TimeRequest()
        {
            var path = Path.Combine(directory, "time.request");
            if (!File.Exists(path)) return;
            var used = path + "." + DateTime.UtcNow.Ticks;
            File.Move(path, used);
            if ((DateTime.UtcNow - File.GetLastWriteTimeUtc(used)).Duration().TotalSeconds > 10) return;
            var op = File.ReadAllText(used).Trim();
            if (op == "resume") { ReleaseTime(); return; }
            if (FlightDriver.Pause || TimeWarp.CurrentRate != 1f) return;
            if (op == "pause" && !frozen && Time.timeScale == 1f)
            {
                frozen = true;
                Time.timeScale = 0f;
                return;
            }
            int count;
            if (frozen && remaining == 0 && int.TryParse(op, out count) && count >= 1 && count <= 500)
            {
                remaining = count;
                Time.timeScale = 1f;
            }
        }

        void Catalog()
        {
            string path = Path.Combine(KSPUtil.ApplicationRootPath, "saves", Folder);
            if (!Directory.Exists(path)) return;
            var list = new StringBuilder();
            foreach (var file in Directory.GetFiles(path, "Lab-*.sfs"))
            {
                string stem = Path.GetFileNameWithoutExtension(file);
                if (Name.IsMatch(stem)) list.AppendLine(stem);
            }
            File.WriteAllText(Path.Combine(directory, "fixtures.txt"), list.ToString());
        }

        void FixedUpdate()
        {
            if (frozen && remaining > 0 && --remaining == 0) Time.timeScale = 0f;
            if (contacts == null && !tracing) return;
            if (Time.realtimeSinceStartup > recordUntil) { CloseRecorder(); return; }
            if (contacts != null) contacts.Sample();
            if (tracing) DeploymentJournal.Sample();
        }

        void CloseRecorder()
        {
            if (tracing) DeploymentJournal.Close();
            tracing = false;
            if (contacts != null) contacts.Close();
            contacts = null;
        }

        void OnDestroy() { if (stepOwner == this) stepOwner = null; if (directory != null) LabFault.Clear(); ReleaseTime(); CloseRecorder(); }

        void Awake()
        {
            if (!Array.Exists(Environment.GetCommandLineArgs(), s => s == "-pylonExperiment"))
            {
                enabled = false;
                return;
            }
            directory = Path.Combine(KSPUtil.ApplicationRootPath, "PluginData", "PyLoNLab");
            Directory.CreateDirectory(directory);
            Catalog();
            if (Array.Exists(Environment.GetCommandLineArgs(), s => s == "-pylonStepControl"))
                stepOwner = this;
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
            if (pulse != null)
            {
                ObserveStep();
                return;
            }
            if (busy || Time.realtimeSinceStartup < nextCheck) return;
            nextCheck = Time.realtimeSinceStartup + 0.2f;
            try
            {
                bool menu = HighLogic.LoadedScene == GameScenes.MAINMENU;
                bool flight = HighLogic.LoadedSceneIsFlight && FlightGlobals.ready
                    && HighLogic.SaveFolder == Folder && HighLogic.CurrentGame.Mode == Game.Modes.SANDBOX;
                if (!flight && frozen) ReleaseTime();
                if (!menu && !flight) return;
                if (flight && trial != null) TimeRequest();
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
                        if ((DateTime.UtcNow-File.GetLastWriteTimeUtc(archiveSave)).Duration().TotalSeconds > 30)
                            throw new InvalidDataException("Stale save request");
                        GamePersistence.SaveGame(label, Folder, SaveMode.ABORT);
                        Catalog();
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
                ReleaseTime();
                busy = true;
                CloseRecorder();
                LabFault.Clear();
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
            if (v == null || v.packed || !HighLogic.LoadedSceneIsFlight || HighLogic.SaveFolder != Folder)
            {
                busy = false;
                Debug.LogError("[PyLoNLab] Lost fixture during initialization");
                yield break;
            }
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
            try { LabFault.Arm(v, Path.ChangeExtension(init, ".fault")); }
            catch (Exception ex) { Debug.LogError("[PyLoNLab] " + ex); yield break; }
            stepVessel = v;
            recordUntil = Time.realtimeSinceStartup + 600;
            try
            {
                if (Array.Exists(Environment.GetCommandLineArgs(), s => s == "-pylonContacts"))
                    contacts = new ContactRecorder(FlightGlobals.ActiveVessel, Path.Combine(directory, trial));
                if (Array.Exists(Environment.GetCommandLineArgs(), s => s == "-pylonTimeline"))
                {
                    RuntimeSession.Observe();
                    DeploymentJournal.Open(FlightGlobals.ActiveVessel, Path.Combine(directory, trial),
                        trial.Substring(0, trial.IndexOf('_')));
                    tracing = true;
                }
                Survey(FlightGlobals.ActiveVessel);
                string ready = Path.Combine(directory, trial + ".ready");
                File.WriteAllText(ready + ".tmp", instance);
                File.Move(ready + ".tmp", ready);
                Debug.Log("[PyLoNLab] Ready " + trial);
            }
            catch (Exception ex)
            {
                CloseRecorder();
                Debug.LogError("[PyLoNLab] Recorder initialization failed: " + ex);
            }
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

