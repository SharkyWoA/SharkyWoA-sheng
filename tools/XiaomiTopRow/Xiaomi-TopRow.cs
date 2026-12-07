using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.IO;
using System.Management;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;

internal sealed class XiaomiTopRow : Form
{
    private const int PrintScreen = 0x2C;
    private const int F1 = 0x70;
    private const int F12 = 0x7B;
    private const int ActionBrightnessDown = 0x101;
    private const int ActionBrightnessUp = 0x102;
    private const int ActionMic = 0x103;
    private const int ActionLock = 0x104;
    private const uint InputKeyUp = 2;
    private const uint Injected = 0x10;
    private const uint HookKeyUp = 0x80;
    private const uint SelfTestTag = 0x584D5454;
    private const uint OutputTag = 0x584D4658;
    private const int MediaMatchTime = 70;
    private const string StartupKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private const string StartupValue = "XiaomiTopRow";
    private const string PreferencesKey = @"Software\XiaomiTopRow";
    private const string BacklightLevelSetting = "BacklightLevel";
    private const string BacklightOnLevelSetting = "BacklightOnLevel";
    private const int DefaultBacklightLevel = 40;
    private const int BacklightRetryCount = 5;
    private static readonly int NotificationPathOffset = Marshal.OffsetOf(typeof(DeviceInterfaceNotification), "FirstCharacter").ToInt32();
    private static readonly int ShowWindowMessage = RegisterWindowMessage("XiaomiTopRow.ShowWindow");

    // Observed virtual keys in top-row order, with zero for HID-only brightness.
    private static readonly int[] OriginalKeys = { 0, 0, 0x83, PrintScreen, 0x87, 0xB1, 0xB3, 0xB0, 0xAD, 0xAE, 0xAF, 0x84 };
    private static readonly int[] FunctionScans = { 0x3B, 0x3C, 0x3D, 0x3E, 0x3F, 0x40, 0x41, 0x42, 0x43, 0x44, 0x57, 0x58 };
    private static readonly int[] FnActions = { ActionBrightnessDown, ActionBrightnessUp, ActionMic, PrintScreen, 0, 0xB1, 0xB3, 0xB0, 0xAD, 0xAE, 0xAF, ActionLock };

    private readonly Dictionary<int, int> active = new Dictionary<int, int>();
    private readonly Dictionary<IntPtr, bool> brightnessDevices = new Dictionary<IntPtr, bool>();
    private readonly Dictionary<int, int> recentMediaHooks = new Dictionary<int, int>();
    private readonly List<MediaReport> mediaReports = new List<MediaReport>();
    private readonly Queue<int> actions = new Queue<int>();
    private readonly object actionLock = new object();
    private readonly Input[] oneInput = new Input[1];
    private readonly HookCallback callback;
    private readonly bool selfTest;
    private readonly string selfTestPath;
    private readonly string verifyPath;
    private readonly Label state;
    private readonly CheckBox media;
    private readonly CheckBox brightness;
    private readonly CheckBox reverse;
    private readonly CheckBox autoStart;
    private readonly Button start;
    private readonly Button stop;
    private readonly TrackBar backlightLevel;
    private readonly Label backlightPercentage;
    private readonly Label backlightStatus;
    private readonly Button applyBacklight;
    private readonly Button switchBacklightOn;
    private readonly Button switchBacklightOff;
    private readonly Button refreshBacklight;
    private readonly TextBox test;
    private readonly NotifyIcon tray;
    private readonly ContextMenuStrip trayMenu;
    private readonly ToolStripMenuItem trayStart;
    private readonly ToolStripMenuItem trayStop;
    private readonly Icon keyboardIcon;
    private IntPtr hook;
    private int brightnessKey;
    private IntPtr consumerDevice;
    private long brightnessRepeatTime;
    private MediaReport heldMedia;
    private volatile bool actionWorkerRunning;
    private volatile bool running;
    private bool rawRegistered;
    private bool wtsRegistered;
    private bool launchInTray;
    private bool exitRequested;
    private bool updatingAutoStart;
    private bool backlightAvailable;
    private bool backlightBusy;
    private bool backlightInitialized;
    private bool backlightRestorePending;
    private bool backlightDeviceArrived;
    private int backlightRestoreRetries = BacklightRetryCount;
    private IntPtr backlightNotification;
    private int? savedBacklightLevel;
    private int lastBacklightLevel;
    private int sendFailures;
    private int selfTestExit = 1;
    private readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval = 25 };
    private readonly System.Windows.Forms.Timer backlightRetry = new System.Windows.Forms.Timer { Interval = 2000 };

    [STAThread]
    private static int Main(string[] args)
    {
        string selfTestPath = args.Length == 2 && args[0] == "--self-test" ? args[1] : null;
        int verifyIndex = Array.IndexOf(args, "--verify");
        string verifyPath = verifyIndex >= 0 && verifyIndex + 1 < args.Length ? args[verifyIndex + 1] : null;
        bool launchAtLogin = Array.IndexOf(args, "--startup") >= 0;
        string mutexName = selfTestPath == null ? "Local\\XiaomiTopRowMapper" : "Local\\XiaomiTopRowMapperSelfTest";
        bool first;
        using (var mutex = new Mutex(true, mutexName, out first))
        {
            if (!first)
            {
                if (!launchAtLogin && ShowWindowMessage != 0)
                    PostMessage(new IntPtr(0xFFFF), ShowWindowMessage, IntPtr.Zero, IntPtr.Zero);
                return 0;
            }
            Application.EnableVisualStyles();
            using (var window = new XiaomiTopRow(selfTestPath, verifyPath, launchAtLogin))
            {
                Application.Run(window);
                return selfTestPath == null ? 0 : window.selfTestExit;
            }
        }
    }

    private XiaomiTopRow(string selfTestPath, string verifyPath, bool launchAtLogin)
    {
        this.selfTestPath = selfTestPath;
        this.verifyPath = verifyPath;
        selfTest = selfTestPath != null;
        launchInTray = launchAtLogin;
        savedBacklightLevel = ReadBacklightPreference(BacklightLevelSetting, 0);
        lastBacklightLevel = savedBacklightLevel.GetValueOrDefault() > 0
            ? savedBacklightLevel.Value
            : ReadBacklightPreference(BacklightOnLevelSetting, 1) ?? DefaultBacklightLevel;
        callback = OnKeyboard;
        Text = "小米键盘顶排映射";
        Font = SystemFonts.MessageBoxFont;
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.Dpi;
        Size = new Size(760, 625);
        MinimumSize = new Size(680, 580);
        keyboardIcon = CreateKeyboardIcon();
        Icon = keyboardIcon;

        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, Padding = new Padding(18), RowCount = 14 };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        for (int i = 0; i < 12; i++) layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));

        state = new Label { Text = "映射已关闭", AutoSize = true, Margin = new Padding(3, 8, 3, 12), Font = new Font(Font.FontFamily, 15) };
        var keys = MakeLabel("F3 键帽标注为禁用麦克风，F5 键帽标注为唤起小爱同学。Windows 下 Fn+F5 仍发送标准 F5。");
        var limits = MakeLabel("F1、F2 无法单独转换为标准 F 键。启用补发后，原亮度动作仍会触发。");
        limits.ForeColor = Color.FromArgb(132, 74, 19);
        media = MakeCheckBox("媒体、音量键映射为 F6–F11（全局，补发时原动作可能同时触发）", ReadPreference("Media", true));
        brightness = MakeCheckBox("按亮度键时补发标准 F1 / F2", ReadPreference("Brightness", false));
        reverse = MakeCheckBox("启用 Fn 快捷动作（含锁屏，影响所有键盘的 F 键）", ReadPreference("FnActions", false));
        autoStart = MakeCheckBox("登录 Windows 时在托盘启动映射", !selfTest && IsAutoStartEnabled());
        media.CheckedChanged += delegate { SavePreference("Media", media.Checked); };
        brightness.CheckedChanged += delegate { SavePreference("Brightness", brightness.Checked); };
        reverse.CheckedChanged += delegate { SavePreference("FnActions", reverse.Checked); };
        autoStart.CheckedChanged += OnAutoStartChanged;
        var buttons = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, Margin = new Padding(0, 10, 0, 6) };
        start = new Button { Text = "启动映射", AutoSize = true, MinimumSize = new Size(110, 30) };
        stop = new Button { Text = "关闭映射", AutoSize = true, MinimumSize = new Size(110, 30), Enabled = false };
        start.Click += delegate { StartMapping(); };
        stop.Click += delegate { StopMapping(); };
        buttons.Controls.Add(start);
        buttons.Controls.Add(stop);
        var help = MakeLabel("最小化或关闭窗口会收进托盘。右键托盘图标可启动、关闭映射或退出程序。");
        backlightStatus = MakeLabel("键盘背光 · 正在检查驱动");
        var backlightControls = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, Margin = new Padding(0, 0, 0, 8) };
        backlightLevel = new TrackBar { Minimum = 0, Maximum = 100, TickStyle = TickStyle.None, LargeChange = 10,
            Value = savedBacklightLevel ?? lastBacklightLevel, Width = 182, Height = 30, AutoSize = false, Enabled = false, AccessibleName = "键盘背光亮度" };
        backlightPercentage = MakeLabel(backlightLevel.Value + "%");
        backlightLevel.ValueChanged += delegate { backlightPercentage.Text = backlightLevel.Value + "%"; };
        applyBacklight = new Button { Text = "应用并保存", AutoSize = true, Enabled = false };
        switchBacklightOn = new Button { Text = "打开背光", AutoSize = true, Enabled = false };
        switchBacklightOff = new Button { Text = "关闭背光", AutoSize = true, Enabled = false };
        refreshBacklight = new Button { Text = "重新检测", AutoSize = true };
        applyBacklight.Click += delegate { RunBacklightCommand(backlightLevel.Value); };
        switchBacklightOn.Click += delegate { RunBacklightCommand(lastBacklightLevel); };
        switchBacklightOff.Click += delegate { RunBacklightCommand(0); };
        refreshBacklight.Click += delegate { CheckBacklight(); };
        backlightControls.Controls.AddRange(new Control[] { backlightLevel, backlightPercentage, applyBacklight,
            switchBacklightOn, switchBacklightOff, refreshBacklight });
        var testLabel = MakeLabel("点击测试框后，按 F3、Ctrl+F3、Ctrl+F5 或 Alt+F4 查看收到的键。");
        var footer = MakeLabel("开发者 “蕊蕊”　技术力由GPT提供");
        footer.ForeColor = SystemColors.GrayText;
        footer.Margin = new Padding(3, 12, 3, 0);
        test = new TextBox { Dock = DockStyle.Fill, Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, ShortcutsEnabled = false };
        layout.Controls.Add(state, 0, 0);
        layout.Controls.Add(keys, 0, 1);
        layout.Controls.Add(limits, 0, 2);
        layout.Controls.Add(media, 0, 3);
        layout.Controls.Add(brightness, 0, 4);
        layout.Controls.Add(reverse, 0, 5);
        layout.Controls.Add(autoStart, 0, 6);
        layout.Controls.Add(buttons, 0, 7);
        layout.Controls.Add(help, 0, 8);
        layout.Controls.Add(backlightStatus, 0, 9);
        layout.Controls.Add(backlightControls, 0, 10);
        layout.Controls.Add(testLabel, 0, 11);
        layout.Controls.Add(test, 0, 12);
        layout.Controls.Add(footer, 0, 13);
        Controls.Add(layout);

        trayMenu = new ContextMenuStrip();
        trayMenu.Items.Add("打开映射工具", null, delegate { ShowFromTray(); });
        trayMenu.Items.Add(new ToolStripSeparator());
        trayStart = new ToolStripMenuItem("启动映射", null, delegate { StartMapping(); });
        trayStop = new ToolStripMenuItem("关闭映射", null, delegate { StopMapping(); });
        trayMenu.Items.AddRange(new ToolStripItem[] { trayStart, trayStop, new ToolStripSeparator() });
        trayMenu.Items.Add("退出程序", null, delegate { ExitApplication(); });
        tray = new NotifyIcon { Icon = keyboardIcon, ContextMenuStrip = trayMenu };
        tray.DoubleClick += delegate { ShowFromTray(); };
        UpdateTray();
        tray.Visible = true;
        timer.Tick += OnTick;
        backlightRetry.Tick += delegate { CheckBacklight(); };
    }

    private static Label MakeLabel(string text)
    {
        return new Label { AutoSize = true, Text = text, Margin = new Padding(3, 4, 3, 7) };
    }

    private static CheckBox MakeCheckBox(string text, bool selected)
    {
        return new CheckBox { AutoSize = true, Text = text, Checked = selected, Margin = new Padding(3, 3, 3, 8) };
    }

    private static Icon CreateKeyboardIcon()
    {
        using (var image = new Bitmap(32, 32))
        using (var drawing = Graphics.FromImage(image))
        using (var background = new SolidBrush(Color.FromArgb(15, 93, 121)))
        {
            drawing.FillRectangle(background, 1, 6, 30, 21);
            for (int row = 0; row < 2; row++)
                for (int col = 0; col < 5; col++)
                    drawing.FillRectangle(Brushes.White, 5 + col * 5, 10 + row * 5, 3, 3);
            drawing.FillRectangle(Brushes.White, 9, 21, 14, 2);
            IntPtr handle = image.GetHicon();
            try { return (Icon)Icon.FromHandle(handle).Clone(); }
            finally { DestroyIcon(handle); }
        }
    }

    private bool ReadPreference(string name, bool defaultValue)
    {
        int? value = ReadSetting(name);
        return value.HasValue ? value.Value != 0 : defaultValue;
    }

    private int? ReadBacklightPreference(string name, int minimum)
    {
        int? value = ReadSetting(name);
        return value >= minimum && value <= 100 ? value : null;
    }

    private int? ReadSetting(string name)
    {
        if (selfTest) return null;
        try
        {
            using (var key = Registry.CurrentUser.OpenSubKey(PreferencesKey))
            {
                object value = key == null ? null : key.GetValue(name);
                return value is int ? (int?)value : null;
            }
        }
        catch (Exception error) { if (!IsSettingsError(error)) throw; return null; }
    }

    private void SavePreference(string name, bool enabled)
    {
        if (selfTest) return;
        try
        {
            using (var key = Registry.CurrentUser.CreateSubKey(PreferencesKey))
                key.SetValue(name, enabled ? 1 : 0, RegistryValueKind.DWord);
        }
        catch (Exception error) { if (!IsSettingsError(error)) throw; state.Text = "这次的选项可用，Windows 未能保存设置"; }
    }

    private static bool IsAutoStartEnabled()
    {
        try
        {
            using (var key = Registry.CurrentUser.OpenSubKey(StartupKey))
                return key != null && key.GetValue(StartupValue) is string;
        }
        catch (Exception error) { if (!IsSettingsError(error)) throw; return false; }
    }

    private void OnAutoStartChanged(object sender, EventArgs e)
    {
        if (updatingAutoStart || selfTest) return;
        try
        {
            using (var key = Registry.CurrentUser.CreateSubKey(StartupKey))
            {
                if (autoStart.Checked)
                {
                    string command = "\"" + Application.ExecutablePath + "\" --startup";
                    if (command.Length > 260) throw new IOException("请把程序放到路径更短的位置后再启用自启动。");
                    key.SetValue(StartupValue, command, RegistryValueKind.String);
                }
                else key.DeleteValue(StartupValue, false);
            }
        }
        catch (Exception error)
        {
            if (!IsSettingsError(error)) throw;
            updatingAutoStart = true;
            autoStart.Checked = IsAutoStartEnabled();
            updatingAutoStart = false;
            MessageBox.Show(this, error.Message, "无法更新自启动", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
    }

    private static bool IsSettingsError(Exception error)
    {
        return error is IOException || error is UnauthorizedAccessException || error is System.Security.SecurityException;
    }

    private bool SaveBacklightPreference(int level)
    {
        if (level > 0) lastBacklightLevel = level;
        try
        {
            using (var key = Registry.CurrentUser.CreateSubKey(PreferencesKey))
            {
                if (level == 0)
                    key.SetValue(BacklightOnLevelSetting, lastBacklightLevel, RegistryValueKind.DWord);
                key.SetValue(BacklightLevelSetting, level, RegistryValueKind.DWord);
            }
            savedBacklightLevel = level;
            return true;
        }
        catch (Exception error) { if (!IsSettingsError(error)) throw; return false; }
    }

    private void InitializeBacklight()
    {
        if (backlightInitialized) return;
        backlightInitialized = true;
        var filter = new DeviceInterfaceNotification
        {
            Size = Marshal.SizeOf(typeof(DeviceInterfaceNotification)), Type = 5, InterfaceClass = XiaomiBacklight.InterfaceClass
        };
        backlightNotification = RegisterDeviceNotification(Handle, ref filter, 0);
        backlightRestorePending = true;
        CheckBacklight();
    }

    private void CheckBacklight()
    {
        if (backlightBusy) return;
        if (backlightDeviceArrived)
        {
            backlightDeviceArrived = false;
            backlightRestorePending = true;
            backlightRestoreRetries = BacklightRetryCount;
        }
        RunBacklightCommand(backlightRestorePending ? savedBacklightLevel : null, backlightRestorePending);
    }

    private void RunBacklightCommand(int? requestedLevel, bool restoring = false)
    {
        if (backlightBusy) return;
        backlightRetry.Stop();
        backlightBusy = true;
        SetBacklightControlState();
        ThreadPool.QueueUserWorkItem(delegate
        {
            int actual = -1;
            string failure = null;
            try
            {
                int level = XiaomiBacklight.GetOrSet(requestedLevel);
                if (requestedLevel.HasValue && level != requestedLevel.Value)
                    throw new IOException("驱动返回的背光亮度与设定值不符。");
                actual = level;
            }
            catch (NotSupportedException) { failure = "当前键盘驱动未提供背光控制"; }
            catch (Win32Exception error) { failure = "键盘背光访问失败（Windows 错误 " + error.NativeErrorCode + "）"; }
            catch (IOException error) { failure = error.Message; }
            try
            {
                BeginInvoke((MethodInvoker)delegate
                {
                    backlightBusy = false;
                    backlightAvailable = actual >= 0;
                    if (backlightAvailable)
                    {
                        backlightRestorePending = false;
                        backlightLevel.Value = actual;
                        backlightStatus.Text = actual == 0 ? "键盘背光 · 已设为关闭" : "键盘背光 · 设定亮度 " + actual + "%";
                        bool shouldSave = restoring ? !requestedLevel.HasValue : requestedLevel.HasValue;
                        if (shouldSave && !SaveBacklightPreference(actual))
                            backlightStatus.Text += "（Windows 未能保存设置）";
                    }
                    else
                    {
                        backlightStatus.Text = "键盘背光 · " + failure;
                        if (restoring && backlightRestoreRetries > 0)
                        {
                            backlightRestoreRetries--;
                            backlightRetry.Start();
                        }
                    }
                    Verify(backlightStatus.Text);
                    SetBacklightControlState();
                });
            }
            catch (InvalidOperationException) { }
        });
    }

    private void SetBacklightControlState()
    {
        refreshBacklight.Enabled = !backlightBusy;
        backlightLevel.Enabled = applyBacklight.Enabled = switchBacklightOn.Enabled = switchBacklightOff.Enabled =
            backlightAvailable && !backlightBusy;
    }

    private void StartMapping()
    {
        if (running) return;
        hook = SetWindowsHookEx(13, callback, GetModuleHandle(null), 0);
        if (hook == IntPtr.Zero)
        {
            state.Text = "无法启动映射 (" + Marshal.GetLastWin32Error() + ")";
            return;
        }
        running = true;
        sendFailures = 0;
        wtsRegistered = WTSRegisterSessionNotification(Handle, 0);
        start.Enabled = false;
        stop.Enabled = true;
        media.Enabled = brightness.Enabled = reverse.Enabled = false;
        state.Text = "映射运行中";
        if (brightness.Checked || media.Checked)
        {
            rawRegistered = RegisterRaw(0x100 | 0x2000, Handle);
            if (!rawRegistered) state.Text = "映射运行中，亮度及媒体键的 HID 监听启动失败";
        }
        timer.Start();
        UpdateTray();
        if (Visible && ContainsFocus) test.Focus();
        Verify("ON");
    }

    private void StopMapping()
    {
        if (!running) return;
        Verify("OFF");
        running = false;
        timer.Stop();
        lock (actionLock) actions.Clear();
        if (hook != IntPtr.Zero)
        {
            UnhookWindowsHookEx(hook);
            hook = IntPtr.Zero;
        }
        ReleaseKeys();
        if (rawRegistered)
        {
            RegisterRaw(1, IntPtr.Zero);
            rawRegistered = false;
        }
        if (wtsRegistered)
        {
            WTSUnRegisterSessionNotification(Handle);
            wtsRegistered = false;
        }
        brightnessDevices.Clear();
        start.Enabled = true;
        stop.Enabled = false;
        media.Enabled = brightness.Enabled = reverse.Enabled = true;
        state.Text = "映射已关闭";
        UpdateTray();
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        if (!e.Cancel && !exitRequested && e.CloseReason == CloseReason.UserClosing)
        {
            e.Cancel = true;
            Hide();
        }
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        StopMapping();
        tray.Visible = false;
        tray.Dispose();
        trayMenu.Dispose();
        keyboardIcon.Dispose();
        timer.Dispose();
        if (backlightNotification != IntPtr.Zero) UnregisterDeviceNotification(backlightNotification);
        backlightRetry.Dispose();
        base.OnFormClosed(e);
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        if (tray != null && WindowState == FormWindowState.Minimized) Hide();
    }

    protected override void SetVisibleCore(bool value)
    {
        if (value && launchInTray)
        {
            launchInTray = false;
            if (!IsHandleCreated) CreateHandle();
            BeginInvoke((MethodInvoker)delegate
            {
                StartMapping();
                Verify("LOGIN " + ProcessArchitecture() + " hidden=" + !Visible + " tray=" + tray.Visible + " mapping=" + running);
                if (!selfTest) InitializeBacklight();
            });
            return;
        }
        base.SetVisibleCore(value);
    }

    private void UpdateTray()
    {
        tray.Text = "小米键盘顶排映射 · " + (running ? "运行中" : "已关闭");
        trayStart.Enabled = !running;
        trayStop.Enabled = running;
    }

    private void ShowFromTray()
    {
        if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
        Show();
        Activate();
        SetForegroundWindow(Handle);
        Verify("WINDOW visible=" + Visible);
    }

    private void ExitApplication()
    {
        exitRequested = true;
        Close();
    }

    private IntPtr OnKeyboard(int code, IntPtr message, IntPtr data)
    {
        if (code == 0 && running)
        {
            var key = (HookKey)Marshal.PtrToStructure(data, typeof(HookKey));
            if ((key.Flags & Injected) == 0 || (selfTest && key.Extra.ToUInt64() == SelfTestTag))
            {
                bool up = (key.Flags & HookKeyUp) != 0;
                int vk = (int)key.Vk;
                if (!up && media.Checked && IsMediaKey(vk) && !active.ContainsKey(vk) && MatchMediaHook(vk, (int)key.Time))
                {
                    active[vk] = -1;
                    return new IntPtr(1);
                }
                if (ConvertKey(vk, up)) return new IntPtr(1);
            }
        }
        return CallNextHookEx(hook, code, message, data);
    }

    private bool ConvertKey(int vk, bool up)
    {
        int target;
        if (active.TryGetValue(vk, out target))
        {
            if (up)
            {
                active.Remove(vk);
                if (target > 0 && target < 0x100) return SendKey(target, true);
            }
            else if (target > 0 && target < 0x100) SendKey(target, false);
            return target != 0;
        }

        int index = Array.IndexOf(OriginalKeys, vk, 2);
        if (index >= 0 && (index < 5 || index > 10 || media.Checked))
        {
            target = F1 + index;
            if (!up)
            {
                if (!SendKey(target, false)) return false;
                active[vk] = target;
                return true;
            }
            // This keyboard can expose a bare Print Screen as a release only.
            if (vk == PrintScreen) return SendTap(target);
        }

        if (!up && reverse.Checked && vk >= F1 && vk <= F12)
        {
            target = ModifiersDown() ? 0 : FnActions[vk - F1];
            if (target >= 0x100) QueueAction(target);
            else if (target > 0 && !SendKey(target, false)) target = 0;
            active[vk] = target;
            return target != 0;
        }
        return false;
    }

    private void ReleaseKeys()
    {
        foreach (int target in active.Values)
            if (target > 0 && target < 0x100) SendKey(target, true);
        active.Clear();
        brightnessKey = 0;
        consumerDevice = IntPtr.Zero;
        heldMedia = null;
        mediaReports.Clear();
        recentMediaHooks.Clear();
    }

    private static bool ModifiersDown()
    {
        return IsDown(0x10) || IsDown(0x11) || IsDown(0x12) || IsDown(0x5B) || IsDown(0x5C);
    }

    private static bool IsDown(int vk) { return (GetAsyncKeyState(vk) & 0x8000) != 0; }

    private void OnTick(object sender, EventArgs e)
    {
        if (sendFailures > 0)
        {
            state.Text = "映射运行中，Windows 拒绝了部分模拟按键";
            Verify("SendInput failed");
            sendFailures = 0;
        }
        SendMediaFallbacks();
        long now = DateTime.UtcNow.Ticks;
        if (brightnessKey == 0 || now < brightnessRepeatTime) return;
        SendTap(brightnessKey);
        brightnessRepeatTime = now + TimeSpan.TicksPerMillisecond * 100;
    }

    private static bool IsMediaKey(int vk) { return vk >= 0xAD && vk <= 0xB3 && vk != 0xB2; }

    private bool MatchMediaHook(int vk, int time)
    {
        for (int i = mediaReports.Count - 1; i >= 0; i--)
        {
            MediaReport report = mediaReports[i];
            int elapsed = unchecked(time - report.Started);
            if (report.Vk != vk || report.HookSeen || elapsed < -MediaMatchTime || elapsed > MediaMatchTime) continue;
            report.HookSeen = true;
            return report.Sent;
        }
        recentMediaHooks[vk] = time;
        return false;
    }

    private void SendMediaFallbacks()
    {
        int now = Environment.TickCount;
        for (int i = 0; i < mediaReports.Count; i++)
        {
            MediaReport report = mediaReports[i];
            if (!report.HookSeen && unchecked(now - report.NextSend) >= 0)
            {
                bool first = !report.Sent;
                report.Sent |= SendTap(F1 + Array.IndexOf(OriginalKeys, report.Vk));
                report.NextSend = first ? unchecked(report.Started + 500) : unchecked(now + 100);
                if (first) Verify("HID media fallback: " + ((Keys)report.Vk));
            }
            if (report.HookSeen || (report.Released && unchecked(now - report.Started) >= MediaMatchTime))
                mediaReports.RemoveAt(i--);
        }
    }

    private bool SendKey(int vk, bool up)
    {
        oneInput[0] = MakeInput(vk, up ? InputKeyUp : 0, OutputTag, true);
        if (SendInput(1, oneInput, InputSize) == 1) return true;
        sendFailures++;
        return false;
    }

    private bool SendTap(int vk)
    {
        var inputs = new[] { MakeInput(vk, 0, OutputTag, true), MakeInput(vk, InputKeyUp, OutputTag, true) };
        uint sent = SendInput(2, inputs, InputSize);
        if (sent == 2) return true;
        if (sent == 1) SendKey(vk, true);
        sendFailures++;
        return false;
    }

    private static Input MakeInput(int vk, uint flags, uint tag, bool sendScan)
    {
        bool isFunction = sendScan && vk >= F1 && vk <= F12;
        if (vk == PrintScreen || (vk >= 0xAD && vk <= 0xB3)) flags |= 1;
        return new Input { Type = 1, Data = new InputData { Key = new KeyboardInput {
            Vk = isFunction ? (ushort)0 : (ushort)vk,
            Scan = isFunction ? (ushort)FunctionScans[vk - F1] : (ushort)0,
            Flags = flags | (isFunction ? 8u : 0u),
            Extra = new UIntPtr(tag)
        } } };
    }

    private bool RegisterRaw(uint flags, IntPtr window)
    {
        var device = new RawDevice { Page = 0x0C, Usage = 1, Flags = flags, Target = window };
        return RegisterRawInputDevices(new[] { device }, 1, (uint)Marshal.SizeOf(typeof(RawDevice)));
    }

    protected override void WndProc(ref Message message)
    {
        if (ShowWindowMessage != 0 && message.Msg == ShowWindowMessage)
        {
            ShowFromTray();
            return;
        }
        // The vendor HID collection reappears when the magnetic keyboard is attached or unfolded.
        if (message.Msg == 0x0219 && message.WParam.ToInt64() == 0x8000 &&
            backlightInitialized && message.LParam != IntPtr.Zero &&
            Marshal.ReadInt32(message.LParam, 4) == 5 &&
            Marshal.ReadInt32(message.LParam) >= NotificationPathOffset + sizeof(char))
        {
            string path = Marshal.PtrToStringUni(IntPtr.Add(message.LParam, NotificationPathOffset));
            if (XiaomiBacklight.MatchesCollectionPath(path, "06#"))
            {
                backlightDeviceArrived = true;
                backlightRetry.Start();
            }
        }
        if (running)
        {
            if (message.Msg == 0xFF && rawRegistered) ReadConsumerInput(message.LParam);
            if (message.Msg == 0xFE && message.WParam.ToInt64() == 2)
            {
                brightnessDevices.Remove(message.LParam);
                if (consumerDevice == message.LParam)
                {
                    brightnessKey = 0;
                    heldMedia = null;
                    mediaReports.Clear();
                }
            }
            if ((message.Msg == 0x218 && message.WParam.ToInt64() == 4) ||
                (message.Msg == 0x2B1 && message.WParam.ToInt64() == 7)) ReleaseKeys();
        }
        base.WndProc(ref message);
    }

    private void ReadConsumerInput(IntPtr message)
    {
        uint headerLength = (uint)Marshal.SizeOf(typeof(RawHeader));
        uint length = 0;
        if (GetRawInputData(message, 0x10000003, IntPtr.Zero, ref length, headerLength) == uint.MaxValue || length < headerLength + 8) return;
        IntPtr buffer = Marshal.AllocHGlobal((int)length);
        try
        {
            uint bytes = GetRawInputData(message, 0x10000003, buffer, ref length, headerLength);
            if (bytes == uint.MaxValue || bytes < headerLength + 8 || Marshal.ReadInt32(buffer) != 2) return;
            var header = (RawHeader)Marshal.PtrToStructure(buffer, typeof(RawHeader));
            if (!IsXiaomiConsumer(header.Device)) return;
            int offset = (int)headerLength;
            int reportSize = Marshal.ReadInt32(buffer, offset);
            int count = Marshal.ReadInt32(buffer, offset + 4);
            if (reportSize != 3 || count <= 0 || (long)count * reportSize > bytes - headerLength - 8) return;
            offset += 8;
            for (int i = 0; i < count; i++, offset += reportSize)
            {
                if (Marshal.ReadByte(buffer, offset) != 6) continue;
                int usage = (ushort)Marshal.ReadInt16(buffer, offset + 1);
                consumerDevice = header.Device;
                if (media.Checked) ReadMediaReport(usage, GetMessageTime());
                int next = !brightness.Checked ? 0 : usage == 0x70 ? F1 : usage == 0x6F ? F1 + 1 : 0;
                if (next == brightnessKey) continue;
                brightnessKey = next;
                if (next == 0) continue;
                SendTap(next);
                brightnessRepeatTime = DateTime.UtcNow.Ticks + TimeSpan.TicksPerMillisecond * 500;
            }
        }
        finally { Marshal.FreeHGlobal(buffer); }
    }

    private void ReadMediaReport(int usage, int time)
    {
        int vk;
        switch (usage)
        {
            case 0xB6: vk = 0xB1; break;
            case 0xCD: vk = 0xB3; break;
            case 0xB5: vk = 0xB0; break;
            case 0xE2: vk = 0xAD; break;
            case 0xEA: vk = 0xAE; break;
            case 0xE9: vk = 0xAF; break;
            default: vk = 0; break;
        }
        if (heldMedia != null)
        {
            if (heldMedia.Vk == vk) return;
            heldMedia.Released = true;
            heldMedia = null;
        }
        if (vk == 0) return;
        int hookTime;
        bool seen = recentMediaHooks.TryGetValue(vk, out hookTime) && Math.Abs((long)unchecked(time - hookTime)) <= MediaMatchTime;
        if (seen) recentMediaHooks.Remove(vk);
        heldMedia = new MediaReport { Vk = vk, Started = time, NextSend = unchecked(time + MediaMatchTime), HookSeen = seen };
        if (!seen) mediaReports.Add(heldMedia);
    }

    private bool IsXiaomiConsumer(IntPtr device)
    {
        bool isXiaomi;
        if (brightnessDevices.TryGetValue(device, out isXiaomi)) return isXiaomi;
        uint length = 0;
        if (GetRawInputDeviceInfo(device, 0x20000007, null, ref length) == uint.MaxValue || length == 0) return false;
        var name = new StringBuilder((int)length);
        if (GetRawInputDeviceInfo(device, 0x20000007, name, ref length) == uint.MaxValue) return false;
        var info = new RawHidInfo { Size = (uint)Marshal.SizeOf(typeof(RawHidInfo)) };
        uint infoLength = info.Size;
        isXiaomi = XiaomiBacklight.MatchesCollectionPath(name.ToString(), "02#") &&
            GetRawInputDeviceInfo(device, 0x2000000b, ref info, ref infoLength) != uint.MaxValue &&
            info.Type == 2 && info.Vendor == XiaomiBacklight.VendorId && info.Product == XiaomiBacklight.ProductId;
        brightnessDevices[device] = isXiaomi;
        return isXiaomi;
    }

    private void QueueAction(int target)
    {
        lock (actionLock)
        {
            actions.Enqueue(target);
            if (actionWorkerRunning) return;
            actionWorkerRunning = true;
            ThreadPool.QueueUserWorkItem(delegate { RunActions(); });
        }
    }

    private void RunActions()
    {
        while (true)
        {
            int action;
            lock (actionLock)
            {
                if (actions.Count == 0) { actionWorkerRunning = false; return; }
                action = actions.Dequeue();
            }
            if (!running) continue;
            try
            {
                if (action == ActionBrightnessUp || action == ActionBrightnessDown)
                    ChangeBrightness(action == ActionBrightnessUp ? 10 : -10);
                else if (action == ActionMic) ToggleMic();
                else if (action == ActionLock && !LockWorkStation()) throw new Win32Exception(Marshal.GetLastWin32Error());
            }
            catch (Exception error)
            {
                try { BeginInvoke((MethodInvoker)delegate { if (running) test.AppendText("Fn 动作失败：" + error.Message + Environment.NewLine); }); }
                catch (InvalidOperationException) { }
            }
        }
    }

    private static void ChangeBrightness(int delta)
    {
        using (var monitors = new ManagementObjectSearcher(@"root\wmi", "SELECT * FROM WmiMonitorBrightness WHERE Active = TRUE"))
        using (var methods = new ManagementObjectSearcher(@"root\wmi", "SELECT * FROM WmiMonitorBrightnessMethods WHERE Active = TRUE"))
        using (var monitorRecords = monitors.Get())
        using (var methodRecords = methods.Get())
        {
            foreach (ManagementObject monitor in monitorRecords)
            using (monitor)
            {
                foreach (ManagementObject method in methodRecords)
                using (method)
                {
                    if (!String.Equals((string)monitor["InstanceName"], (string)method["InstanceName"], StringComparison.OrdinalIgnoreCase)) continue;
                    int value = Math.Max(0, Math.Min(100, (byte)monitor["CurrentBrightness"] + delta));
                    using (var input = method.GetMethodParameters("WmiSetBrightness"))
                    {
                        input["Timeout"] = 0u;
                        input["Brightness"] = (byte)value;
                        using (var output = method.InvokeMethod("WmiSetBrightness", input, null))
                            if (output == null || Convert.ToUInt32(output["ReturnValue"]) != 0) throw new InvalidOperationException("屏幕驱动拒绝调整亮度。");
                    }
                    return;
                }
            }
        }
        throw new InvalidOperationException("没有找到可调亮度的内置屏幕。");
    }

    private static void ToggleMic()
    {
        object enumerator = Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")));
        IAudioDevice device = null;
        object endpoint = null;
        try
        {
            ((IAudioEnumerator)enumerator).GetDefaultAudioEndpoint(1, 0, out device);
            Guid iid = typeof(IEndpointVolume).GUID;
            device.Activate(ref iid, 23, IntPtr.Zero, out endpoint);
            var volume = (IEndpointVolume)endpoint;
            bool muted;
            volume.GetMute(out muted);
            volume.SetMute(!muted, IntPtr.Zero);
        }
        finally
        {
            if (endpoint != null) Marshal.ReleaseComObject(endpoint);
            if (device != null) Marshal.ReleaseComObject(device);
            Marshal.ReleaseComObject(enumerator);
        }
    }

    protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
    {
        Keys code = keyData & Keys.KeyCode;
        if (test != null && test.Focused && ((code >= Keys.F1 && code <= Keys.F24) || code == Keys.PrintScreen))
        {
            string name = ((keyData & Keys.Control) != 0 ? "Ctrl+" : "") + ((keyData & Keys.Alt) != 0 ? "Alt+" : "") +
                ((keyData & Keys.Shift) != 0 ? "Shift+" : "") + code;
            test.AppendText(name + Environment.NewLine);
            Verify(name);
            return true;
        }
        return base.ProcessCmdKey(ref msg, keyData);
    }

    protected override void OnShown(EventArgs e)
    {
        base.OnShown(e);
        Verify("READY " + ProcessArchitecture());
        if (!selfTest)
        {
            InitializeBacklight();
            return;
        }
        var stepTimer = new System.Windows.Forms.Timer { Interval = 400 };
        int phase = 0;
        bool trayVerified = false;
        var expires = DateTime.UtcNow.AddSeconds(12);
        stepTimer.Tick += delegate
        {
            if (phase < 3 && GetForegroundWindow() != Handle)
            {
                if (DateTime.UtcNow < expires) { Activate(); return; }
                stepTimer.Dispose();
                File.WriteAllText(selfTestPath, "The test window did not get keyboard focus.");
                ExitApplication();
                return;
            }
            switch (phase++)
            {
                case 0:
                    StartMapping();
                    break;
                case 1:
                    SendTest(0x83, 0x11, false);
                    SendTest(0x87, 0x11, false);
                    SendTest(PrintScreen, 0x12, false);
                    SendTest(PrintScreen, 0, true);
                    SendTest(0xB3, 0, false);
                    break;
                case 2:
                    Close();
                    trayVerified = !Visible && tray.Visible && running;
                    ShowFromTray();
                    trayVerified &= Visible && trayStop.Enabled && !trayStart.Enabled;
                    trayStop.PerformClick();
                    trayVerified &= !running && trayStart.Enabled;
                    test.Focus();
                    SendTest(0x83, 0, false);
                    break;
                default:
                    stepTimer.Dispose();
                    string expected = String.Join(Environment.NewLine, new[] { "Ctrl+F3", "Ctrl+F5", "Alt+F4", "F4", "F7", "F20", "" });
                    selfTestExit = test.Text == expected && trayVerified ? 0 : 1;
                    File.WriteAllText(selfTestPath, "Process architecture: " + ProcessArchitecture() + Environment.NewLine + test.Text +
                        "Tray close/restore/stop: " + (trayVerified ? "PASS" : "FAIL") + Environment.NewLine + "Exit=" + selfTestExit);
                    ExitApplication();
                    break;
            }
        };
        stepTimer.Start();
    }

    private void Verify(string text)
    {
        if (verifyPath == null) return;
        try { File.AppendAllText(verifyPath, text + Environment.NewLine); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    private static string ProcessArchitecture()
    {
        ushort process, os;
        if (!IsWow64Process2(GetCurrentProcess(), out process, out os)) return "unknown";
        ushort machine = process == 0 ? os : process;
        if (machine == 0xAA64) return "ARM64";
        if (machine == 0x8664) return "x64";
        return "0x" + machine.ToString("X4");
    }

    private static void SendTest(int vk, int modifier, bool releaseOnly)
    {
        var keys = new List<Input>();
        if (modifier > 0) keys.Add(MakeInput(modifier, 0, SelfTestTag, false));
        if (!releaseOnly) keys.Add(MakeInput(vk, 0, SelfTestTag, false));
        keys.Add(MakeInput(vk, InputKeyUp, SelfTestTag, false));
        if (modifier > 0) keys.Add(MakeInput(modifier, InputKeyUp, SelfTestTag, false));
        SendInput((uint)keys.Count, keys.ToArray(), InputSize);
    }

    [StructLayout(LayoutKind.Sequential)] private struct Input { public uint Type; public InputData Data; }
    [StructLayout(LayoutKind.Explicit)] private struct InputData
    {
        [FieldOffset(0)] public KeyboardInput Key;
        [FieldOffset(0)] public MouseInput Mouse; // The union's native size follows its largest member.
    }
    [StructLayout(LayoutKind.Sequential)] private struct KeyboardInput { public ushort Vk, Scan; public uint Flags, Time; public UIntPtr Extra; }
    [StructLayout(LayoutKind.Sequential)] private struct MouseInput { public int X, Y; public uint MouseData, Flags, Time; public UIntPtr Extra; }
    [StructLayout(LayoutKind.Sequential)] private struct HookKey { public uint Vk, Scan, Flags, Time; public UIntPtr Extra; }
    [StructLayout(LayoutKind.Sequential)] private struct RawDevice { public ushort Page, Usage; public uint Flags; public IntPtr Target; }
    [StructLayout(LayoutKind.Sequential)] private struct RawHeader { public uint Type, Size; public IntPtr Device, WParam; }
    private sealed class MediaReport { public int Vk, Started, NextSend; public bool HookSeen, Sent, Released; }
    private static readonly int InputSize = Marshal.SizeOf(typeof(Input));
    private delegate IntPtr HookCallback(int code, IntPtr message, IntPtr data);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern IntPtr SetWindowsHookEx(int kind, HookCallback callback, IntPtr module, uint thread);
    [DllImport("user32.dll")] private static extern IntPtr CallNextHookEx(IntPtr hook, int code, IntPtr message, IntPtr data);
    [DllImport("user32.dll")] private static extern bool UnhookWindowsHookEx(IntPtr hook);
    [DllImport("user32.dll")] private static extern short GetAsyncKeyState(int vk);
    [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int RegisterWindowMessage(string name);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern bool PostMessage(IntPtr window, int message, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")] private static extern bool DestroyIcon(IntPtr icon);
    [DllImport("user32.dll")] private static extern int GetMessageTime();
    [DllImport("user32.dll", SetLastError = true)] private static extern uint SendInput(uint count, Input[] inputs, int size);
    [DllImport("user32.dll", SetLastError = true)] private static extern bool LockWorkStation();
    [StructLayout(LayoutKind.Sequential)] private struct DeviceInterfaceNotification
    {
        public int Size, Type, Reserved;
        public Guid InterfaceClass;
        public ushort FirstCharacter;
    }

    [StructLayout(LayoutKind.Explicit, Size = 32)] private struct RawHidInfo
    {
        [FieldOffset(0)] public uint Size;
        [FieldOffset(4)] public uint Type;
        [FieldOffset(8)] public uint Vendor;
        [FieldOffset(12)] public uint Product;
    }

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr RegisterDeviceNotification(IntPtr recipient, ref DeviceInterfaceNotification filter, uint flags);
    [DllImport("user32.dll", SetLastError = true)] private static extern bool UnregisterDeviceNotification(IntPtr handle);
    [DllImport("user32.dll", SetLastError = true)] private static extern bool RegisterRawInputDevices(RawDevice[] devices, uint count, uint size);
    [DllImport("user32.dll", SetLastError = true)] private static extern uint GetRawInputData(IntPtr input, uint command, IntPtr buffer, ref uint size, uint header);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern uint GetRawInputDeviceInfo(IntPtr device, uint command, StringBuilder buffer, ref uint size);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern uint GetRawInputDeviceInfo(IntPtr device, uint command, ref RawHidInfo buffer, ref uint size);
    [DllImport("wtsapi32.dll")] private static extern bool WTSRegisterSessionNotification(IntPtr window, int flags);
    [DllImport("wtsapi32.dll")] private static extern bool WTSUnRegisterSessionNotification(IntPtr window);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] private static extern IntPtr GetModuleHandle(string name);
    [DllImport("kernel32.dll")] private static extern IntPtr GetCurrentProcess();
    [DllImport("kernel32.dll")] private static extern bool IsWow64Process2(IntPtr process, out ushort processMachine, out ushort nativeMachine);

    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioEnumerator
    {
        void EnumAudioEndpoints();
        void GetDefaultAudioEndpoint(int dataFlow, int role, out IAudioDevice device);
    }

    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioDevice
    {
        void Activate(ref Guid iid, uint context, IntPtr activation, [MarshalAs(UnmanagedType.IUnknown)] out object instance);
    }

    // Unused methods reserve slots in the native IAudioEndpointVolume vtable.
    [ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IEndpointVolume
    {
        void RegisterControlChangeNotify(); void UnregisterControlChangeNotify(); void GetChannelCount();
        void SetMasterVolumeLevel(); void SetMasterVolumeLevelScalar(); void GetMasterVolumeLevel();
        void GetMasterVolumeLevelScalar(); void SetChannelVolumeLevel(); void SetChannelVolumeLevelScalar();
        void GetChannelVolumeLevel(); void GetChannelVolumeLevelScalar();
        void SetMute([MarshalAs(UnmanagedType.Bool)] bool mute, IntPtr context);
        void GetMute([MarshalAs(UnmanagedType.Bool)] out bool mute);
    }
}

internal static class XiaomiBacklight
{
    internal const ushort VendorId = 0x15D9;
    internal const ushort ProductId = 0x00A3;
    internal static readonly Guid InterfaceClass = new Guid("4D1E55B2-F16F-11CF-88CB-001111000030");
    private const byte ReportId = 0x1F;
    private const ushort UsagePage = 0xFF56;
    private const ushort Usage = 1;
    private const uint ReportSize = 2;

    public static int GetOrSet(int? requestedLevel)
    {
        if (requestedLevel.HasValue && (requestedLevel.Value < 0 || requestedLevel.Value > 100))
            throw new ArgumentOutOfRangeException("requestedLevel");

        Guid hidClass = InterfaceClass;
        IntPtr interfaces = SetupDiGetClassDevs(ref hidClass, IntPtr.Zero, IntPtr.Zero, 0x12);
        if (interfaces == new IntPtr(-1)) throw new Win32Exception(Marshal.GetLastWin32Error());
        try
        {
            for (uint index = 0; ; index++)
            {
                var device = new DeviceInterface { Size = Marshal.SizeOf(typeof(DeviceInterface)) };
                if (!SetupDiEnumDeviceInterfaces(interfaces, IntPtr.Zero, ref hidClass, index, ref device))
                {
                    int error = Marshal.GetLastWin32Error();
                    if (error == 259) throw new NotSupportedException();
                    throw new Win32Exception(error);
                }
                string path = GetDevicePath(interfaces, ref device);
                if (!MatchesCollectionPath(path, "")) continue;

                // Inspect attributes without taking ownership of the input collections.
                using (var probe = OpenDevice(path, 0))
                    if (probe.IsInvalid || !IsBacklightCollection(probe)) continue;

                using (var control = OpenDevice(path, 0xC0000000))
                {
                    if (control.IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
                    if (requestedLevel.HasValue)
                    {
                        var request = new byte[] { ReportId, (byte)requestedLevel.Value };
                        if (!HidD_SetFeature(control, request, ReportSize)) throw new Win32Exception(Marshal.GetLastWin32Error());
                    }
                    var response = new byte[] { ReportId, 0 };
                    if (!HidD_GetFeature(control, response, ReportSize)) throw new Win32Exception(Marshal.GetLastWin32Error());
                    if (response[0] != ReportId || response[1] > 100) throw new IOException("驱动返回了无效的背光亮度。");
                    return response[1];
                }
            }
        }
        finally { SetupDiDestroyDeviceInfoList(interfaces); }
    }

    internal static bool MatchesCollectionPath(string path, string collection)
    {
        return path != null &&
            (path.IndexOf("HID#NANO8030&Col" + collection, StringComparison.OrdinalIgnoreCase) >= 0 ||
             path.IndexOf("HID#HIDKBD&Col" + collection, StringComparison.OrdinalIgnoreCase) >= 0);
    }

    private static string GetDevicePath(IntPtr interfaces, ref DeviceInterface device)
    {
        uint size;
        SetupDiGetDeviceInterfaceDetail(interfaces, ref device, IntPtr.Zero, 0, out size, IntPtr.Zero);
        if (size < 8 || size > 65536) return null;
        IntPtr detail = Marshal.AllocHGlobal((int)size);
        try
        {
            Marshal.WriteInt32(detail, IntPtr.Size == 8 ? 8 : 6);
            if (!SetupDiGetDeviceInterfaceDetail(interfaces, ref device, detail, size, out size, IntPtr.Zero)) return null;
            return Marshal.PtrToStringUni(IntPtr.Add(detail, 4));
        }
        finally { Marshal.FreeHGlobal(detail); }
    }

    private static bool IsBacklightCollection(SafeFileHandle device)
    {
        var attributes = new HidAttributes { Size = Marshal.SizeOf(typeof(HidAttributes)) };
        if (!HidD_GetAttributes(device, ref attributes) || attributes.Vendor != VendorId || attributes.Product != ProductId) return false;
        IntPtr descriptor;
        if (!HidD_GetPreparsedData(device, out descriptor)) return false;
        try
        {
            HidCaps caps;
            return HidP_GetCaps(descriptor, out caps) == 0x00110000 &&
                caps.UsagePage == UsagePage && caps.Usage == Usage && caps.FeatureReportByteLength == ReportSize;
        }
        finally { HidD_FreePreparsedData(descriptor); }
    }

    private static SafeFileHandle OpenDevice(string path, uint access)
    {
        return CreateFile(path, access, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
    }

    [StructLayout(LayoutKind.Sequential)] private struct DeviceInterface
    {
        public int Size;
        public Guid InterfaceClass;
        public int Flags;
        public IntPtr Reserved;
    }

    [StructLayout(LayoutKind.Sequential)] private struct HidAttributes { public int Size; public ushort Vendor, Product, Version; }
    [StructLayout(LayoutKind.Explicit, Size = 64)] private struct HidCaps
    {
        [FieldOffset(0)] public ushort Usage;
        [FieldOffset(2)] public ushort UsagePage;
        [FieldOffset(8)] public ushort FeatureReportByteLength;
    }

    [DllImport("setupapi.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr SetupDiGetClassDevs(ref Guid id, IntPtr enumerator, IntPtr window, uint flags);
    [DllImport("setupapi.dll", SetLastError = true)]
    private static extern bool SetupDiEnumDeviceInterfaces(IntPtr info, IntPtr device, ref Guid id, uint index, ref DeviceInterface data);
    [DllImport("setupapi.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool SetupDiGetDeviceInterfaceDetail(IntPtr info, ref DeviceInterface data, IntPtr detail, uint size, out uint required, IntPtr device);
    [DllImport("setupapi.dll")] private static extern bool SetupDiDestroyDeviceInfoList(IntPtr info);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern SafeFileHandle CreateFile(string path, uint access, uint share, IntPtr security, uint disposition, uint flags, IntPtr template);
    [DllImport("hid.dll")] [return: MarshalAs(UnmanagedType.U1)]
    private static extern bool HidD_GetAttributes(SafeFileHandle handle, ref HidAttributes attributes);
    [DllImport("hid.dll")] [return: MarshalAs(UnmanagedType.U1)]
    private static extern bool HidD_GetPreparsedData(SafeFileHandle handle, out IntPtr descriptor);
    [DllImport("hid.dll")] [return: MarshalAs(UnmanagedType.U1)]
    private static extern bool HidD_FreePreparsedData(IntPtr descriptor);
    [DllImport("hid.dll")] private static extern int HidP_GetCaps(IntPtr descriptor, out HidCaps caps);
    [DllImport("hid.dll", SetLastError = true)] [return: MarshalAs(UnmanagedType.U1)]
    private static extern bool HidD_SetFeature(SafeFileHandle handle, byte[] report, uint length);
    [DllImport("hid.dll", SetLastError = true)] [return: MarshalAs(UnmanagedType.U1)]
    private static extern bool HidD_GetFeature(SafeFileHandle handle, [In, Out] byte[] report, uint length);
}
