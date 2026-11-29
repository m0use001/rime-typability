' Run the Typability engine watchdog with no visible window.
' Scheduled task "TypabilityWatchdog" points here (wscript.exe is a GUI app;
' style 0 hides the cmd console it launches).
' Pure ASCII on purpose.
Option Explicit

Dim sh
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "D:\Uniability\Typability"
sh.Run "cmd /c ""D:\Uniability\Typability\tools\engine-watchdog.cmd""", 0, False
