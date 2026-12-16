// A fake `claude` CLI for the black-box suite (Box.fake_claude): no LLM, no account. C# 5, built with .NET Framework's
// csc.exe, so a Box needs no Python. Files next to the exe:
//   calls.txt   each start's arguments, one line per start (written by it)
//   inbox.txt   each message it was sent, one JSON line each (written by it)
//   answer.txt  the text of every answer (read at each turn, so a test can change it)
//   delay.txt   if there: seconds to wait before answering; an interrupt (`chat cancel`) ends the wait and the turn
// `claude auth status` prints a signed-in state; `claude -p --input-format stream-json ...` reads one JSON line per
// message and answers in stream-json as Claude Code does (a text delta, then a result).
using System;
using System.Collections.Concurrent;
using System.IO;
using System.Text;
using System.Threading;

class FakeClaude
{
    static readonly string Here = Path.GetDirectoryName(System.Reflection.Assembly.GetEntryAssembly().Location);

    static string Esc(string s)
    {
        var b = new StringBuilder();
        foreach (char c in s)
        {
            if (c == '"' || c == '\\') b.Append('\\').Append(c);
            else if (c < ' ' || c > '~') b.AppendFormat("\\u{0:x4}", (int)c);
            else b.Append(c);
        }
        return b.ToString();
    }

    static int Main(string[] args)
    {
        File.AppendAllText(Path.Combine(Here, "calls.txt"), string.Join(" ", args).Replace("\r", " ").Replace("\n", " ") + "\n");
        var o = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false));
        o.AutoFlush = true;
        if (args.Length >= 2 && args[0] == "auth" && args[1] == "status")
        {
            o.WriteLine("{\"loggedIn\": true, \"email\": \"fake@example.invalid\", \"authMethod\": \"claude.ai\", \"apiProvider\": \"firstParty\"}");
            return 0;
        }
        if (args.Length >= 1 && args[0] == "--version")
        {
            o.WriteLine("2.0.0 (Claude Code)");
            return 0;
        }
        if (Array.IndexOf(args, "-p") < 0)
        {
            Console.Error.WriteLine("fake claude: only `auth status`, `--version` and `-p` are known");
            return 1;
        }
        var input = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
        var lines = new BlockingCollection<string>();
        new Thread(() => { string l; while ((l = input.ReadLine()) != null) lines.Add(l); lines.CompleteAdding(); })
            { IsBackground = true }.Start();
        o.WriteLine("{\"type\":\"system\",\"subtype\":\"init\",\"model\":\"fake\",\"mcp_servers\":[]}");
        string line;
        while (lines.TryTake(out line, -1))
        {
            if (line.Trim().Length == 0 || line.Contains("\"control_request\"")) continue;
            File.AppendAllText(Path.Combine(Here, "inbox.txt"), line + "\n");
            string delay = Path.Combine(Here, "delay.txt");
            bool interrupted = false;
            if (File.Exists(delay))
            {
                DateTime until = DateTime.Now.AddSeconds(int.Parse(File.ReadAllText(delay).Trim()));
                string next;
                while (!interrupted && DateTime.Now < until)
                {
                    if (lines.TryTake(out next, 200)) interrupted = next.Contains("\"interrupt\"");
                }
            }
            if (!interrupted)
            {
                string answer = File.ReadAllText(Path.Combine(Here, "answer.txt"), Encoding.UTF8);
                o.WriteLine("{\"type\":\"stream_event\",\"event\":{\"type\":\"content_block_delta\",\"delta\":{\"type\":\"text_delta\",\"text\":\""
                            + Esc(answer) + "\"}}}");
            }
            o.WriteLine("{\"type\":\"result\",\"subtype\":\"" + (interrupted ? "error_during_execution" : "success")
                        + "\",\"duration_ms\":10,\"num_turns\":1,\"total_cost_usd\":0}");
        }
        return 0;
    }
}
