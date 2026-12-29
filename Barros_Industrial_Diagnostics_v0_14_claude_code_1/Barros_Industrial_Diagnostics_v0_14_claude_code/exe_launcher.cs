// Launcher of the single-file program. make_exe.py compiles it and adds the portable folder as a zip at the end of the file.
// The folder keeps the first name of the program, so the notes written before the new name are still found.
// First start: unpacks to %LOCALAPPDATA%\Barros_Industrial_Diagnostics\<build>. Next starts: opens the program at once.
// The technician's comments and notes are in the folder my_data, outside the build, so a newer exe keeps them.
// Written for the C# 5 compiler that comes with Windows.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("@NAME@")]
[assembly: AssemblyProduct("@NAME@")]
[assembly: AssemblyVersion("@VERSION@.0.0")]

static class Launcher
{
    const string Build = "@BUILD@", Mark = "PORTABLE_COPY.txt", Title = "@NAME@";
    static string home, target;
    static Exception error;

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        home = Environment.GetEnvironmentVariable("BARROS_HOME");      // another folder, for tests
        if (string.IsNullOrEmpty(home)) home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Barros_Industrial_Diagnostics");
        target = Path.Combine(home, Build);
        try
        {
            bool fresh = false;
            using (Mutex one = new Mutex(false, "Barros_Industrial_Diagnostics_unpack"))
            {
                try { if (!one.WaitOne(0)) { MessageBox.Show("The program is already being prepared. Please wait.", Title); return; } }
                catch (AbandonedMutexException) { }
                try
                {
                    if (!File.Exists(Path.Combine(target, Mark))) { Unpack(); if (error != null) throw error; fresh = true; }
                }
                finally { one.ReleaseMutex(); }
            }
            Start(fresh);
        }
        catch (Exception e) { MessageBox.Show("The program could not be started.\n\n" + e.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error); Environment.ExitCode = 1; }
    }

    static void Unpack()
    {
        Form form = new Form { Text = Title, ClientSize = new Size(440, 96), FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false, MinimizeBox = false, ControlBox = false, StartPosition = FormStartPosition.CenterScreen, Font = new Font("Segoe UI", 9.5f) };
        Label text = new Label { Text = "Preparing the program. This happens only the first time.", Location = new Point(16, 14), AutoSize = true };
        ProgressBar bar = new ProgressBar { Location = new Point(16, 48), Size = new Size(408, 22), Maximum = 1000 };
        form.Controls.Add(text); form.Controls.Add(bar);
        form.Shown += delegate
        {
            Thread work = new Thread(delegate()
            {
                try { Extract(delegate(int k) { form.BeginInvoke((Action)delegate { bar.Value = k; }); }); }
                catch (Exception e) { error = e; }
                form.BeginInvoke((Action)delegate { form.Close(); });
            });
            work.IsBackground = true; work.Start();
        };
        Application.Run(form);
    }

    static void Extract(Action<int> progress)
    {
        string tmp = target + ".tmp";
        Directory.CreateDirectory(home);
        if (Directory.Exists(tmp)) Directory.Delete(tmp, true);
        using (FileStream file = new FileStream(Application.ExecutablePath, FileMode.Open, FileAccess.Read, FileShare.Read, 1 << 16))
        using (ZipArchive zip = new ZipArchive(file, ZipArchiveMode.Read))
        {
            long total = 0, done = 0;
            foreach (ZipArchiveEntry e in zip.Entries) total += e.Length;
            long free = new DriveInfo(Path.GetPathRoot(Path.GetFullPath(home))).AvailableFreeSpace;
            if (free < total + 200000000L) throw new IOException("Not enough free space: " + (total / 1000000 + 200) + " MB are needed in " + home);
            foreach (ZipArchiveEntry e in zip.Entries)
            {
                string path = Path.Combine(tmp, e.FullName.Replace('/', '\\'));
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                e.ExtractToFile(path);
                done += e.Length; progress((int)(done * 1000 / total));
            }
        }
        for (int i = 0; ; i++)      // the antivirus can hold a new file for a moment
        {
            try { Directory.Move(tmp, target); break; }
            catch (IOException) { if (i > 50) throw; Thread.Sleep(200); }
            catch (UnauthorizedAccessException) { if (i > 50) throw; Thread.Sleep(200); }
        }
        foreach (string old in Directory.GetDirectories(home))       // older builds of this program, only the ones not in use
        {
            if (old == target || !File.Exists(Path.Combine(old, Mark))) continue;
            try { string gone = old.EndsWith(".old") ? old : old + ".old"; if (gone != old) Directory.Move(old, gone); Directory.Delete(gone, true); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }

    static void Start(bool fresh)
    {
        ProcessStartInfo info = new ProcessStartInfo(Path.Combine(target, "python\\pythonw.exe"), "-E -s -B \"" + Path.Combine(target, "app\\diagnostics.py") + "\"");
        info.UseShellExecute = false; info.WorkingDirectory = target;
        info.EnvironmentVariables["BARROS_USER_DATA"] = Path.Combine(home, "my_data");
        if (fresh) info.EnvironmentVariables["BARROS_NEW_BUILD"] = "1";
        using (Process p = Process.Start(info))
            if (p.WaitForExit(3000) && p.ExitCode != 0) throw new Exception("The program closed with code " + p.ExitCode + ".");
    }
}
