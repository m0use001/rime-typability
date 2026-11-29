' Run the Typability nightly pipeline with no visible window.
' Scheduled task "TypabilityNightly" points here.
' Pure ASCII on purpose.
Option Explicit

Dim sh
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "D:\Uniability\Typability"
sh.Run "cmd /c ""D:\Uniability\Typability\tools\nightly-finetune.cmd""", 0, False
