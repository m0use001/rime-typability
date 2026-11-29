' run-hidden.vbs - launch a console command with NO visible window.
'
' Why: a scheduled task whose action is "cmd /c foo.cmd" always allocates a
' console window, which flashes in the foreground and steals focus every time
' the task fires. The task setting "Hidden" only hides the task in the
' scheduler UI, it does NOT hide the console window.
'
' Usage:
'   wscript.exe //nologo run-hidden.vbs "C:\path\to\script.cmd" [args...]
'   wscript.exe //nologo run-hidden.vbs "C:\path\to\program.exe" arg1 arg2
'
' Window style 0 = hidden. The child keeps the hidden console, so anything it
' spawns (powershell, ping, schtasks) stays invisible too.
Option Explicit

Dim sh, cmdLine, i, cmdExe

If WScript.Arguments.Count < 1 Then
    WScript.Quit 1
End If

cmdLine = """" & WScript.Arguments(0) & """"
For i = 1 To WScript.Arguments.Count - 1
    cmdLine = cmdLine & " " & WScript.Arguments(i)
Next

' If the target is a .cmd/.bat, it must go through cmd.exe.
cmdExe = LCase(WScript.Arguments(0))
If Right(cmdExe, 4) = ".cmd" Or Right(cmdExe, 4) = ".bat" Then
    cmdLine = "cmd /c " & cmdLine
End If

Set sh = CreateObject("WScript.Shell")
' 0 = hidden window, False = do not wait for it to finish
sh.Run cmdLine, 0, False
WScript.Quit 0
