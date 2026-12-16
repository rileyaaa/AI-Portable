using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

internal static class Fixture {
    [DllImport("kernel32.dll")] static extern uint GetConsoleCP();
    [DllImport("kernel32.dll")] static extern uint GetConsoleOutputCP();
    [DllImport("kernel32.dll")] static extern bool SetConsoleCP(uint codepage);
    [DllImport("kernel32.dll")] static extern bool SetConsoleOutputCP(uint codepage);
    [DllImport("kernel32.dll")] static extern bool GetConsoleMode(IntPtr handle, out uint mode);
    [DllImport("kernel32.dll")] static extern bool SetConsoleMode(IntPtr handle, uint mode);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    static extern IntPtr CreateFileW(string path, uint access, uint share, IntPtr security, uint open, uint flags, IntPtr template);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);

    [StructLayout(LayoutKind.Sequential)]
    struct CursorInfo {
        public uint Size;
        [MarshalAs(UnmanagedType.Bool)] public bool Visible;
    }
    [DllImport("kernel32.dll")] static extern bool GetConsoleCursorInfo(IntPtr handle, out CursorInfo info);
    [DllImport("kernel32.dll")] static extern bool SetConsoleCursorInfo(IntPtr handle, ref CursorInfo info);

    static CursorInfo Cursor(bool write, CursorInfo requested) {
        // Quiet status has stdout redirected, so query its real shared console.
        IntPtr output = CreateFileW("CONOUT$", 0xC0000000, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
        Check(output != new IntPtr(-1), "open cursor console");
        try {
            if (write) Check(SetConsoleCursorInfo(output, ref requested), "change test-owned cursor");
            CursorInfo current;
            Check(GetConsoleCursorInfo(output, out current), "read console cursor");
            return current;
        } finally {
            CloseHandle(output);
        }
    }
    static string CursorText(CursorInfo info) {
        return info.Size.ToString() + ":" + (info.Visible ? "visible" : "hidden");
    }

    static uint InputMode(bool set, uint requested) {
        IntPtr input = CreateFileW("CONIN$", 0xC0000000, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
        Check(input != new IntPtr(-1), "open console input");
        try {
            uint mode;
            Check(GetConsoleMode(input, out mode), "read console input mode");
            if (set) Check(SetConsoleMode(input, requested), "set console input mode");
            return mode;
        } finally {
            CloseHandle(input);
        }
    }
    static string Env(string key) { return Environment.GetEnvironmentVariable(key) ?? ""; }
    static void Check(bool ok, string label) {
        if (!ok) throw new InvalidOperationException(label);
    }
    static string Norm(string path) { return Path.GetFullPath(path).TrimEnd('\\'); }
    static bool Under(string path, string root) {
        return path.Length > 0 && Norm(path).StartsWith(root + "\\", StringComparison.OrdinalIgnoreCase);
    }
    static int Main(string[] args) {
        try {
            string root = Norm(Env("ANTIGRAVITY_PORTABLE_ROOT"));
            string home = Path.Combine(root, "antigravity", "home");
            Check(Norm(AppDomain.CurrentDomain.BaseDirectory) == Path.Combine(root, "cores", "antigravity"), "core path");
            Check(Norm(Env("HOME")) == home && Norm(Env("USERPROFILE")) == home, "home");
            Check(Norm(Env("ANTIGRAVITY_PORTABLE_HOME")) == home, "profile");
            Check(Norm(Env("GEMINI_HOME")) == Path.Combine(home, ".gemini"), "gemini");
            Check(Norm(Environment.CurrentDirectory) == Path.Combine(root, "work"), "work");
            foreach (string key in new[]{"TEMP","TMP","TMPDIR","APPDATA","LOCALAPPDATA","PROGRAMDATA",
                                         "XDG_CACHE_HOME","NPM_CONFIG_CACHE","COREPACK_HOME","PIP_CACHE_DIR"}) {
                Check(Under(Env(key), Path.Combine(root, "antigravity")), "private " + key);
            }
            foreach (string key in new[]{"CODEX_HOME","OPENAI_API_KEY","GOOGLE_API_KEY","GEMINI_API_KEY","HOST_SENTINEL"}) {
                Check(Env(key) == "", "inherited " + key);
            }
            Check(Env("AGY_CLI_FORCE_FILE_TOKEN_STORAGE") == "1" && Env("AGY_CLI_DISABLE_AUTO_UPDATE") == "true", "token/update");
            string state = Path.Combine(home, "synthetic-login.fixture");
            string mutated = Path.Combine(home, "synthetic-console-mode-before.fixture");
            string oldCursor = Path.Combine(home, "synthetic-console-cursor-before.fixture");
            bool extraEffort = File.Exists(Path.Combine(home, "synthetic-extra-effort.fixture"));
            string proxy = Env("HTTPS_PROXY");
            Check(proxy == Env("HTTP_PROXY") && proxy == Env("ALL_PROXY"), "proxy agreement");
            Check(proxy == "" || proxy == "http://127.0.0.1:1080" || proxy == "http://127.0.0.1:18765", "proxy source");
            if (args.Length == 2 && args[0] == "login" && args[1] == "--status") {
                if (File.Exists(oldCursor)) {
                    string observed = CursorText(Cursor(false, new CursorInfo()));
                    File.WriteAllText(Path.Combine(home, "synthetic-console-cursor-after.fixture"),
                                      observed == File.ReadAllText(oldCursor, Encoding.ASCII) ? "restored" : "still-mutated",
                                      Encoding.ASCII);
                }
                if (File.Exists(mutated)) {
                    uint before = UInt32.Parse(File.ReadAllText(mutated, Encoding.ASCII));
                    bool recovered = InputMode(false, 0) == before &&
                        GetConsoleCP() == 65001 && GetConsoleOutputCP() == 65001;
                    File.WriteAllText(Path.Combine(home, "synthetic-console-mode-after.fixture"),
                                      recovered ? "restored" : "still-mutated", Encoding.ASCII);
                    if (!recovered) return 33;
                }
                return File.Exists(state) ? 0 : 1;
            }
            if (args.Length == 2 && args[0] == "login" && args[1] == "--no-browser") {
                Check(!File.Exists(state), "unexpected repeat login");
                Console.WriteLine("FIXTURE_MANUAL_AUTH_READY");
                Check(Console.ReadLine() == "synthetic-only", "fake authentication input");
                File.WriteAllText(state, "synthetic", Encoding.ASCII);
                Console.WriteLine("FIXTURE_MANUAL_AUTH_DONE");
                return 0;
            }
            bool printFixture = File.Exists(Path.Combine(home, "synthetic-print-selector.fixture"));
            if (args.Length == 1 && args[0] == "models") {
                Check(File.Exists(state), "models before auth");
                if (printFixture) File.AppendAllText(Path.Combine(home, "synthetic-print-catalog.fixture"), "1", Encoding.ASCII);
                if (File.Exists(Path.Combine(home, "synthetic-catalog-unavailable.fixture"))) return 61;
                Console.WriteLine("fixture-low    Fixture Model (Low)");
                Console.WriteLine("fixture-high   Fixture Model (High)");
                if (extraEffort) Console.WriteLine("fixture-xhigh  Fixture Model (Extra High)");
                return 0;
            }
            Check(File.Exists(state), "session before auth");
            if (printFixture) {
                Check(args.Length >= 5 && args[0] == "--log-file"
                    && Norm(args[1]) == Path.Combine(Norm(Env("TEMP")), "agy.log")
                    && args[2] == "--sandbox", "headless initial options");
                string printModel = "", printEffort = "";
                int index = 3;
                if (args[index] == "--model") { printModel = args[index + 1]; index += 2; }
                if (args[index] == "--effort") { printEffort = args[index + 1]; index += 2; }
                Check(index + 2 == args.Length && args[index] == "--print" && args[index + 1] == "fixture-text",
                      "headless prompt and scope");
                Check(printModel == "" || printModel == "fixture" || printModel == "fixture-high" ||
                      printModel == "fixture-explicit", "unexpected fixture model");
                Check(printEffort == "" || printEffort == "high" || printEffort == "low", "unexpected fixture effort");
                Check(Console.ReadLine() == "fixture-stdin", "a preparation process consumed redirected input");
                Console.WriteLine("{\"model\":\"" + printModel + "\",\"effort\":\"" + printEffort + "\"}");
                return 0;
            }
            Check(GetConsoleCP() == 65001 && GetConsoleOutputCP() == 65001, "UTF-8 not applied before launch");
            bool resume = args.Length > 0 && args[args.Length - 1] == "--continue";
            int count = args.Length - (resume ? 1 : 0);
            Check(count >= 5 && args[0] == "--log-file"
                && Norm(args[1]) == Path.Combine(Norm(Env("TEMP")), "agy.log")
                && args[2] == "--sandbox" && args[3] == "--settings"
                && (args[4] == "{\"altScreenMode\":\"always\"}" ||
                    args[4] == "{\"altScreenMode\":\"default\"}" ||
                    (File.Exists(Path.Combine(home, "synthetic-color-override.fixture")) &&
                        (args[4] == "{\"colorScheme\":\"terminal\"}" ||
                         args[4] == "{\"colorScheme\":\"terminal\",\"altScreenMode\":\"always\"}" ||
                         args[4] == "{\"colorScheme\":\"terminal\",\"altScreenMode\":\"default\"}"))), "arguments");
            if (File.Exists(Path.Combine(home, "synthetic-color-override.fixture"))) {
                Check(args[4].Contains("\"colorScheme\":\"terminal\""), "missing fixture color override");
                Console.WriteLine("FIXTURE_COLOR_OVERRIDE renderer=" +
                    (args[4].Contains("\"altScreenMode\":\"always\"") ? "always" :
                     (args[4].Contains("\"altScreenMode\":\"default\"") ? "default" : "unset")));
            }
            int option = 5;
            string model = "default", mode = "default";
            if (option + 1 < count && args[option] == "--model") {
                model = args[option + 1];
                option += 2;
            }
            if (option + 1 < count && args[option] == "--mode") {
                mode = args[option + 1];
                Check(mode == "plan" || mode == "accept-edits" || mode == "auto", "unknown explicit mode");
                option += 2;
            }
            Check(option == count, "unexpected option");
            Console.WriteLine("FIXTURE_MODE " + mode);
            Console.WriteLine("FIXTURE_RENDERER " + (args[4].Contains("\"always\"") ? "always" : "default"));
            File.WriteAllText(args[1], "synthetic log", Encoding.ASCII);
            Check(model == "default" || model == "fixture-high" ||
                  (extraEffort && model == "fixture-xhigh"), "unsupported model/effort");
            if (resume) Console.WriteLine("FIXTURE_RESUME");
            Console.WriteLine("FIXTURE_SESSION model=" + model + " proxy=" + (proxy == "" ? "off" : proxy));
            if (File.Exists(Path.Combine(home, "synthetic-console-cursor-error.fixture"))) {
                CursorInfo before = Cursor(false, new CursorInfo());
                CursorInfo changed = new CursorInfo();
                changed.Visible = !before.Visible;
                changed.Size = before.Size == 31 ? 47u : 31u;
                Check(CursorText(Cursor(true, changed)) == CursorText(changed), "fixture cursor mutation");
                File.WriteAllText(oldCursor, CursorText(before), Encoding.ASCII);
                return 39;  // Simulate a renderer without the chance to restore the cursor.
            }
            if (File.Exists(Path.Combine(home, "synthetic-console-error.fixture"))) {
                uint initial = InputMode(false, 0);
                Check((initial & 4) != 0, "input echo starts enabled");
                InputMode(true, initial & ~4u);
                Check(SetConsoleCP(437) && SetConsoleOutputCP(437), "set temporary child code pages");
                Check(GetConsoleCP() == 437 && GetConsoleOutputCP() == 437 &&
                      (InputMode(false, 0) & 4) == 0, "mutation was applied");
                File.WriteAllText(mutated, initial.ToString(), Encoding.ASCII);
                return 37;  // Simulate a renderer exit before its own teardown.
            }
            Check(Console.ReadLine() == "finish", "session end");
            return 0;
        } catch (Exception ex) {
            // Only the fixture's fixed assertion tags, never environment values.
            Console.Error.WriteLine("FIXTURE_FAILURE " + (ex is InvalidOperationException ? ex.Message : ex.GetType().Name));
            return 3;
        }
    }
}

