' Xadrez IA - treino silencioso da IA (self-play) em segundo plano.
' Uso: wscript train_hidden.vbs [minutos]
Dim fso, shell, here, project, pythonw, minutos, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
project = fso.GetParentFolderName(here)
minutos = 5
If WScript.Arguments.Count > 0 Then minutos = WScript.Arguments(0)
pythonw = "pythonw.exe"
If Not shell.Run("where pythonw.exe >nul 2>nul", 0, True) = 0 Then
    pythonw = "C:\Users\marci\AppData\Local\Microsoft\WindowsApps\pythonw.exe"
End If
cmd = "cmd /c cd /d """ & project & """ && """ & pythonw & """ -m engine.launcher --train --minutes " & minutos & " >nul 2>&1"
shell.Run cmd, 0, False
