' Abre o jogo Xadrez IA (sem janela de console)
Dim fso, shell, here, project
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
project = here & "\project"
shell.Run "cmd /c cd /d """ & project & """ && pythonw -m engine.launcher", 1, False
