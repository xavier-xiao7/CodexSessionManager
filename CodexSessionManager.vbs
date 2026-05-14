Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

appDir = fso.GetParentFolderName(WScript.ScriptFullName)
homeDir = shell.ExpandEnvironmentStrings("%USERPROFILE%")
pythonw = homeDir & "\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\pythonw.exe"

If Not fso.FileExists(pythonw) Then
  pythonw = "pythonw.exe"
End If

cmd = """" & pythonw & """ """ & appDir & "\codex_session_app.py" & """"
shell.Run cmd, 0, False
