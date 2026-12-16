using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

internal static class Fixture {
    [DllImport("kernel32.dll")] static extern uint GetConsoleCP();
    [DllImport("kernel32.dll")] static extern uint GetConsoleOutputCP();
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
            string proxy = Env("HTTPS_PROXY");
            Check(proxy == Env("HTTP_PROXY") && proxy == Env("ALL_PROXY"), "proxy agreement");
            Check(proxy == "" || proxy == "http://127.0.0.1:1080" || proxy == "http://127.0.0.1:18765", "proxy source");
            if (args.Length == 2 && args[0] == "login" && args[1] == "--status") {
                if (File.Exists(state)) return 0;
                Console.WriteLine("You are not logged into Antigravity.");
                return 1;
            }
            if (args.Length == 2 && args[0] == "login" && args[1] == "--no-browser") {
                Check(!File.Exists(state), "unexpected repeat login");
                Console.WriteLine("FIXTURE_MANUAL_AUTH_READY");
                Check(Console.ReadLine() == "synthetic-only", "fake authentication input");
                File.WriteAllText(state, "synthetic", Encoding.ASCII);
                Console.WriteLine("FIXTURE_MANUAL_AUTH_DONE");
                return 0;
            }
            if (args.Length == 1 && args[0] == "models") {
                Check(File.Exists(state), "models before auth");
                if (File.Exists(Path.Combine(home, "synthetic-catalog-unavailable.fixture"))) return 61;
                Console.WriteLine("fixture-low    Fixture Model (Low)");
                Console.WriteLine("fixture-high   Fixture Model (High)");
                return 0;
            }
            Check(File.Exists(state), "session before auth");
            Check(GetConsoleCP() == 65001 && GetConsoleOutputCP() == 65001, "UTF-8 not applied before launch");
            bool resume = args.Length > 0 && args[args.Length - 1] == "--continue";
            int count = args.Length - (resume ? 1 : 0);
            Check(count >= 5 && args[0] == "--log-file"
                && Norm(args[1]) == Path.Combine(Norm(Env("TEMP")), "agy.log")
                && args[2] == "--sandbox" && args[3] == "--settings"
                && (args[4] == "{\"altScreenMode\":\"always\"}" ||
                    args[4] == "{\"altScreenMode\":\"default\"}"), "arguments");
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
            Check(model == "default" || model == "fixture-high", "unsupported model/effort");
            if (resume) Console.WriteLine("FIXTURE_RESUME");
            Console.WriteLine("FIXTURE_SESSION model=" + model + " proxy=" + (proxy == "" ? "off" : proxy));
            Check(Console.ReadLine() == "finish", "session end");
            return 0;
        } catch (Exception ex) {
            // Only the fixture's fixed assertion tags, never environment values.
            Console.Error.WriteLine("FIXTURE_FAILURE " + (ex is InvalidOperationException ? ex.Message : ex.GetType().Name));
            return 3;
        }
    }
}

