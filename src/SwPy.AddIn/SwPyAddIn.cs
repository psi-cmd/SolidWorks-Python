using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swpublished;
using SwPy.Scripting;


namespace SwPy
{
    /// <summary>Automation surface returned by ISldWorks.GetAddInObject("HostSolidWorks.RuntimeProbe2").</summary>
    [ComVisible(true)]
    [Guid("c42b5eaa-15c0-43b8-9c0f-e3d202caec98")]
    [InterfaceType(ComInterfaceType.InterfaceIsIDispatch)]
    public interface ISwPyAutomation
    {
        string Version();

        /// <summary>Run code in a named session. Returns JSON: ok, stdout, result, error.</summary>
        string Execute(string session, string code);

        string Inspect(string method, string json);
    }

    [ComVisible(true)]
    [Guid("8e2d37b6-524e-49cb-b018-89ac1a56a635")]
    [ProgId("HostSolidWorks.RuntimeProbe2")]
    [ClassInterface(ClassInterfaceType.None)]
    [ComDefaultInterface(typeof(ISwPyAutomation))]
    public class SwPyAddIn : ISwAddin, ISwPyAutomation
    {
        internal static SwPyAddIn Instance { get; private set; }
        internal ISldWorks Sw { get; private set; }
        internal MainThread Main { get; private set; }
        public bool ConnectToSW(object ThisSW, int Cookie)
        {
            try {
                AssemblyResolver.Install();
                Sw = (ISldWorks)ThisSW;
                Sw.SetAddinCallbackInfo2(0, this, Cookie);
                Main = new MainThread();
                Instance = this;
                Log.Info("Host runtime connected");
                return true;
            } catch (Exception ex) { Log.Error("Connect failed", ex); return false; }
        }
        public bool DisconnectFromSW()
        {
            if (PythonHost.IsStarted) PythonHost.Get(this).Shutdown();
            Main?.Dispose();
            Instance = null;
            return true;
        }
        public void Write(string text, bool error) => Log.Info(text);
        public string Version() => typeof(SwPyAddIn).Assembly.GetName().Version.ToString();
        public string Execute(string session, string code)
        {
            try { return Main.Invoke(() => PythonHost.Get(this).Execute(session, code)); }
            catch (Exception ex) {
                Log.Error("Execute failed", ex);
                return new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(new { ok = false, error = ex.ToString() });
            }
        }
        public string Inspect(string method, string json) => Main.Invoke(() => PythonHost.Get(this).Call(method, json));
    }
}
