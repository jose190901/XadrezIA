' Abre o Xadrez IA (interface estilo chess.com) sem janela de console.
' Inicia o servidor local (project\server\app.py) e abre uma janela do Edge em modo aplicativo.
Dim fso, shell, here, project
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
project = here & "\project"
shell.CurrentDirectory = project
shell.Run "cmd /c cd /d """ & project & """ && pythonw -m server.app", 0, False