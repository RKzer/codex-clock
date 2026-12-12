Option Explicit
Dim shell, fso, root, launcher, pyw, command, envPath, dirs, d, candidate
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = root
launcher = root & "\scripts\launch_desktop.pyw"

' Prefer GUI pythonw.exe (zero console window, zero Windows 11 1-frame flash).
pyw = ""
envPath = shell.ExpandEnvironmentStrings("%PATH%")
dirs = Split(envPath, ";")
For Each d In dirs
    If Len(Trim(d)) > 0 Then
        candidate = Trim(d)
        If Right(candidate, 1) <> "\" Then candidate = candidate & "\"
        If fso.FileExists(candidate & "pythonw.exe") Then
            pyw = candidate & "pythonw.exe"
            Exit For
        End If
    End If
Next
If pyw = "" And fso.FileExists(root & "\.venv\Scripts\pythonw.exe") Then
    pyw = root & "\.venv\Scripts\pythonw.exe"
End If

If pyw <> "" And fso.FileExists(launcher) Then
    command = """" & pyw & """ """ & launcher & """"
Else
    command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & root & "\scripts\start_desktop.ps1"""
End If
shell.Run command, 0, False
