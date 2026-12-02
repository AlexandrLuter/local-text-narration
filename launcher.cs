using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class Launcher {
    [STAThread]
    static void Main() {
        string folder = Path.GetDirectoryName(Application.ExecutablePath);
        try {
            Process.Start(new ProcessStartInfo {
                FileName = Path.Combine(folder, "runtime", "pythonw.exe"),
                Arguments = "\"" + Path.Combine(folder, "app.py") + "\"",
                WorkingDirectory = folder,
                UseShellExecute = false,
                CreateNoWindow = true
            });
        } catch (Exception error) {
            MessageBox.Show("Не удалось запустить приложение. Проверьте, что рядом с ним находится папка runtime.\n\n" + error.Message,
                "Local Text Narration", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
