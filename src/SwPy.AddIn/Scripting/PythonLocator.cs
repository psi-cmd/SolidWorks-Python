using System;
using System.IO;
using Microsoft.Win32;

namespace SwPy.Scripting
{
    internal sealed class PythonInstall
    {
        public string Home;
        public string Dll;
        public override string ToString() => Dll;
    }

    /// <summary>
    /// Finds CPython via python-home.txt, SWPY_PYTHON_HOME, then PEP 514 registrations.
    /// </summary>
    internal static class PythonLocator
    {
        private static readonly string[] Preferred = { "3.12", "3.13", "3.11", "3.14" };

        public static PythonInstall Find()
        {
            var config = Path.Combine(AssemblyResolver.AddInDir, "python-home.txt");
            if (File.Exists(config))
            {
                var home = File.ReadAllText(config).Trim();
                return FromHome(home) ?? throw new InvalidOperationException("HOST_SW_PYTHON_INVALID: configured CPython home is unavailable: " + home + ". Correct python-home.txt or remove it to use registered Python, then restart SOLIDWORKS.");
            }
            var env = Environment.GetEnvironmentVariable("SWPY_PYTHON_HOME");
            if (!string.IsNullOrEmpty(env))
                return FromHome(env) ?? throw new InvalidOperationException($"SWPY_PYTHON_HOME has no python3XX.dll: {env}");

            foreach (var version in Preferred)
            foreach (var hive in new[] { Registry.CurrentUser, Registry.LocalMachine })
            {
                using (var key = hive.OpenSubKey($@"Software\Python\PythonCore\{version}\InstallPath"))
                {
                    var found = FromHome(key?.GetValue(null) as string);
                    if (found != null) return found;
                }
            }

            throw new InvalidOperationException(
                "No supported Python found (3.11-3.14). Install one or set SWPY_PYTHON_HOME.");
        }

        private static PythonInstall FromHome(string home)
        {
            if (string.IsNullOrEmpty(home) || !Directory.Exists(home)) return null;
            foreach (var version in Preferred)
            {
                var dll = Path.Combine(home, "python" + version.Replace(".", "") + ".dll");
                if (File.Exists(dll))
                    return new PythonInstall { Home = home, Dll = dll };
            }
            return null;
        }
    }
}
