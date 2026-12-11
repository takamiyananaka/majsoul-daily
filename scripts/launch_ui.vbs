Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
rootDir = fso.GetParentFolderName(scriptDir)
srcDir = fso.BuildPath(rootDir, "src")

Set procEnv = shell.Environment("Process")
procEnv("PYTHONPATH") = srcDir
shell.CurrentDirectory = rootDir

' Launch via pythonw.exe (zero console window).
shell.Run "pythonw.exe -m majsoul_daily.cli --mode ui", 0, False
