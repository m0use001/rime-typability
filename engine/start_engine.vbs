' Startup entry for the Typability engine (placed in the Windows Startup folder).
' Runs the engine task through the Task Scheduler so the process is owned by
' the OS service, and uses wscript (GUI) so no console window flashes at logon.
' Pure ASCII on purpose.
Option Explicit

Dim sh
Set sh = CreateObject("WScript.Shell")
sh.Run "schtasks /Run /TN ""TypabilityEngineRun""", 0, False
