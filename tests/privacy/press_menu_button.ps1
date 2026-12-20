# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
# Presses the Oxygen button of a browser window through UI Automation, which needs
# neither the mouse nor the focus, and prints "open" or "closed" after each press.
param([int]$BrowserId, [int]$Times, [int]$Pause = 150)

Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

public static class BrowserWindows {
  delegate bool Callback(IntPtr window, IntPtr unused);
  struct Rect { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] static extern bool EnumWindows(Callback callback, IntPtr unused);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint id);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr window, out Rect rect);

  public static int Width(IntPtr window) {
    Rect rect;
    GetWindowRect(window, out rect);
    return rect.Right - rect.Left;
  }

  // The visible windows of a process that are larger than a tooltip.
  public static List<IntPtr> Find(uint processId) {
    var windows = new List<IntPtr>();
    EnumWindows((window, unused) => {
      uint id;
      Rect rect;
      GetWindowThreadProcessId(window, out id);
      if (id == processId && IsWindowVisible(window) && GetWindowRect(window, out rect) &&
          rect.Right - rect.Left > 200 && rect.Bottom - rect.Top > 100) {
        windows.Add(window);
      }
      return true;
    }, IntPtr.Zero);
    return windows;
  }
}
'@

function Wait-For([scriptblock]$Condition, [int]$Seconds) {
  $end = (Get-Date).AddSeconds($Seconds)
  do {
    if ($result = & $Condition) { return $result }
    Start-Sleep -Milliseconds 50
  } while ((Get-Date) -lt $end)
}

# The menu is the only other window of the browser.
function Test-Menu {
  @([BrowserWindows]::Find($BrowserId) | Where-Object { $_ -ne $window }).Count -gt 0
}

# The menu is narrower than any browser window.
$window = Wait-For {
  [BrowserWindows]::Find($BrowserId) | Sort-Object { [BrowserWindows]::Width($_) } |
      Select-Object -Last 1 } 20
if (-not $window) { 'no window'; exit 1 }
$automation = [System.Windows.Automation.AutomationElement]
$isButton = New-Object System.Windows.Automation.PropertyCondition(
    $automation::NameProperty, 'Oxygen menu')
$button = Wait-For {
  $automation::FromHandle($window).FindFirst(
      [System.Windows.Automation.TreeScope]::Descendants, $isButton) } 20
if (-not $button) { 'no button'; exit 1 }
$press = $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
for ($i = 0; $i -lt $Times; $i++) {
  $wasOpen = Test-Menu
  $press.Invoke()
  $null = Wait-For { (Test-Menu) -ne $wasOpen } 5
  if (Test-Menu) { 'open' } else { 'closed' }
  # Like a person, who can't click again while the window is still closing.
  Start-Sleep -Milliseconds $Pause
}
