// UIA bridge on the managed client (System.Windows.Automation), used by uiagent.explore.bridge,
// because the native IUIAutomation COM path returns empty trees on some PCs (ASSUMPTIONS A9).
// Protocol: one JSON command per stdin line, one JSON reply per stdout line.
//   {"cmd":"tree","pid":123}                 -> {"ok":true,"ms":..,"windows":[node...]}
//   {"cmd":"act","id":17,"action":"invoke"}  -> {"ok":true,"method":"invoke","pending":false}
//   {"cmd":"rect","id":17}  -> {"ok":true,"rect":[left,top,right,bottom]}   (null when the element has none)
// Node ids are valid until the next "tree" call.
// Build: build.ps1 (csc from .NET Framework 4, C# 5, no install needed). BridgeBackend builds it on first use.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Automation;
using System.Web.Script.Serialization;

class Bridge
{
    static List<AutomationElement> elems = new List<AutomationElement>();
    static CacheRequest cr;

    static AutomationProperty[] props = {
        AutomationElement.NameProperty, AutomationElement.AutomationIdProperty, AutomationElement.ClassNameProperty,
        AutomationElement.ControlTypeProperty, AutomationElement.IsEnabledProperty, AutomationElement.IsOffscreenProperty,
        AutomationElement.NativeWindowHandleProperty, AutomationElement.ProcessIdProperty,
        AutomationElement.IsInvokePatternAvailableProperty, AutomationElement.IsTogglePatternAvailableProperty,
        AutomationElement.IsValuePatternAvailableProperty, AutomationElement.IsExpandCollapsePatternAvailableProperty,
        AutomationElement.IsSelectionItemPatternAvailableProperty, AutomationElement.IsWindowPatternAvailableProperty,
        TogglePattern.ToggleStateProperty, ValuePattern.ValueProperty, ValuePattern.IsReadOnlyProperty,
        ExpandCollapsePattern.ExpandCollapseStateProperty, SelectionItemPattern.IsSelectedProperty,
    };

    [DllImport("shcore.dll")] static extern int SetProcessDpiAwareness(int awareness);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();

    static void Main()
    {
        try { SetProcessDpiAwareness(2); }                       // per monitor
        catch (Exception) { SetProcessDPIAware(); }              // Windows before 8.1
        Console.InputEncoding = new UTF8Encoding(false);
        Console.OutputEncoding = new UTF8Encoding(false);
        cr = new CacheRequest();
        cr.TreeScope = TreeScope.Subtree;
        cr.TreeFilter = Automation.ControlViewCondition;
        foreach (var p in props) cr.Add(p);
        var js = new JavaScriptSerializer();
        string line;
        while ((line = Console.In.ReadLine()) != null)
        {
            if (line.Trim().Length == 0) continue;
            string reply;
            try
            {
                var cmd = js.Deserialize<Dictionary<string, object>>(line);
                var c = (string)cmd["cmd"];
                if (c == "tree") reply = Tree(Convert.ToInt32(cmd["pid"]));
                else if (c == "act") reply = Act(Convert.ToInt32(cmd["id"]), (string)cmd["action"],
                                                 cmd.ContainsKey("value") ? Convert.ToString(cmd["value"]) : null);
                else if (c == "rect") reply = Rect(Convert.ToInt32(cmd["id"]));
                else reply = "{\"ok\":false,\"error\":\"unknown cmd\"}";
            }
            catch (Exception e) { reply = "{\"ok\":false,\"error\":" + Q(e.GetType().Name + ": " + e.Message) + "}"; }
            Console.Out.WriteLine(reply);
            Console.Out.Flush();
        }
    }

    // Where the element is now, in screen pixels (this process is DPI aware, like the Python side that compares it).
    static string Rect(int id)
    {
        var r = elems[id].Current.BoundingRectangle;
        if (r.IsEmpty) return "{\"ok\":true,\"rect\":null}";
        return "{\"ok\":true,\"rect\":[" + (int)r.Left + "," + (int)r.Top + "," + (int)r.Right + "," + (int)r.Bottom + "]}";
    }

    static string Tree(int pid)
    {
        var sw = System.Diagnostics.Stopwatch.StartNew();
        elems.Clear();
        var sb = new StringBuilder("{\"ok\":true,\"windows\":[");
        var tops = AutomationElement.RootElement.FindAll(TreeScope.Children,
            new PropertyCondition(AutomationElement.ProcessIdProperty, pid));
        bool first = true;
        foreach (AutomationElement w in tops)
        {
            AutomationElement c;
            try { using (cr.Activate()) { c = w.GetUpdatedCache(cr); } }
            catch (ElementNotAvailableException) { continue; }
            if (!first) sb.Append(',');
            first = false;
            Emit(c, sb, 0);
        }
        sb.Append("],\"ms\":").Append(sw.ElapsedMilliseconds).Append('}');
        return sb.ToString();
    }

    static object P(AutomationElement e, AutomationProperty p)
    {
        try
        {
            var v = e.GetCachedPropertyValue(p, true);
            return v == AutomationElement.NotSupported ? null : v;
        }
        catch { return null; }
    }

    static void Emit(AutomationElement e, StringBuilder sb, int depth)
    {
        int id = elems.Count;
        elems.Add(e);
        var ct = P(e, AutomationElement.ControlTypeProperty) as ControlType;
        string role = ct == null ? "unknown" : ct.ProgrammaticName.Replace("ControlType.", "").ToLowerInvariant();
        sb.Append("{\"id\":").Append(id)
          .Append(",\"role\":").Append(Q(role))
          .Append(",\"ct\":").Append(ct == null ? 0 : ct.Id)
          .Append(",\"name\":").Append(Q(P(e, AutomationElement.NameProperty) as string))
          .Append(",\"aid\":").Append(Q(P(e, AutomationElement.AutomationIdProperty) as string))
          .Append(",\"cls\":").Append(Q(P(e, AutomationElement.ClassNameProperty) as string))
          .Append(",\"hwnd\":").Append(Convert.ToInt64(P(e, AutomationElement.NativeWindowHandleProperty) ?? 0))
          .Append(",\"enabled\":").Append(B(P(e, AutomationElement.IsEnabledProperty)))
          .Append(",\"offscreen\":").Append(B(P(e, AutomationElement.IsOffscreenProperty)));
        var pats = new List<string>();
        if (B(P(e, AutomationElement.IsInvokePatternAvailableProperty)) == "true") pats.Add("invoke");
        if (B(P(e, AutomationElement.IsTogglePatternAvailableProperty)) == "true") pats.Add("toggle");
        if (B(P(e, AutomationElement.IsValuePatternAvailableProperty)) == "true") pats.Add("value");
        if (B(P(e, AutomationElement.IsExpandCollapsePatternAvailableProperty)) == "true") pats.Add("expand");
        if (B(P(e, AutomationElement.IsSelectionItemPatternAvailableProperty)) == "true") pats.Add("select");
        if (B(P(e, AutomationElement.IsWindowPatternAvailableProperty)) == "true") pats.Add("window");
        sb.Append(",\"patterns\":[");
        for (int i = 0; i < pats.Count; i++) sb.Append(i > 0 ? "," : "").Append(Q(pats[i]));
        sb.Append(']');
        if (pats.Contains("toggle")) sb.Append(",\"toggle\":").Append(Q(Convert.ToString(P(e, TogglePattern.ToggleStateProperty))));
        if (pats.Contains("expand")) sb.Append(",\"expand\":").Append(Q(Convert.ToString(P(e, ExpandCollapsePattern.ExpandCollapseStateProperty))));
        if (pats.Contains("value")) sb.Append(",\"readonly\":").Append(B(P(e, ValuePattern.IsReadOnlyProperty)));
        if (pats.Contains("value"))
        {
            var v = P(e, ValuePattern.ValueProperty) as string;
            if (v != null && v.Length > 200) v = v.Substring(0, 200);
            sb.Append(",\"value\":").Append(Q(v));
        }
        if (pats.Contains("select")) sb.Append(",\"selected\":").Append(B(P(e, SelectionItemPattern.IsSelectedProperty)));
        AutomationElementCollection kids = null;
        try { kids = e.CachedChildren; } catch { }
        if (kids != null && kids.Count > 0 && depth < 60)
        {
            sb.Append(",\"children\":[");
            bool f = true;
            foreach (AutomationElement k in kids)
            {
                if (!f) sb.Append(',');
                f = false;
                Emit(k, sb, depth + 1);
            }
            sb.Append(']');
        }
        sb.Append('}');
    }

    static string Act(int id, string action, string value)
    {
        if (id < 0 || id >= elems.Count) return "{\"ok\":false,\"error\":\"stale id\"}";
        var e = elems[id];
        string err = null;
        string method = action;
        // Invoke on a button that opens a modal dialog can block until the dialog closes:
        // run on a worker thread and report "pending" after a short wait.
        var t = new Thread(() =>
        {
            try
            {
                switch (action)
                {
                    case "invoke": ((InvokePattern)e.GetCurrentPattern(InvokePattern.Pattern)).Invoke(); break;
                    case "toggle": ((TogglePattern)e.GetCurrentPattern(TogglePattern.Pattern)).Toggle(); break;
                    case "expand": ((ExpandCollapsePattern)e.GetCurrentPattern(ExpandCollapsePattern.Pattern)).Expand(); break;
                    case "collapse": ((ExpandCollapsePattern)e.GetCurrentPattern(ExpandCollapsePattern.Pattern)).Collapse(); break;
                    case "select": ((SelectionItemPattern)e.GetCurrentPattern(SelectionItemPattern.Pattern)).Select(); break;
                    case "setvalue": ((ValuePattern)e.GetCurrentPattern(ValuePattern.Pattern)).SetValue(value ?? ""); break;
                    case "close": ((WindowPattern)e.GetCurrentPattern(WindowPattern.Pattern)).Close(); break;
                    default: err = "unknown action"; break;
                }
            }
            catch (Exception ex) { err = ex.GetType().Name + ": " + ex.Message; }
        });
        t.IsBackground = true;
        t.Start();
        bool done = t.Join(1500);
        if (err != null) return "{\"ok\":false,\"error\":" + Q(err) + "}";
        return "{\"ok\":true,\"method\":" + Q(method) + ",\"pending\":" + (done ? "false" : "true") + "}";
    }

    static string B(object o) { return (o is bool && (bool)o) ? "true" : "false"; }

    static string Q(string s)
    {
        if (s == null) return "\"\"";
        var sb = new StringBuilder("\"");
        foreach (char ch in s)
        {
            if (ch == '"') sb.Append("\\\"");
            else if (ch == '\\') sb.Append("\\\\");
            else if (ch < 0x20) sb.Append("\\u").Append(((int)ch).ToString("x4"));
            else sb.Append(ch);
        }
        return sb.Append('"').ToString();
    }
}
