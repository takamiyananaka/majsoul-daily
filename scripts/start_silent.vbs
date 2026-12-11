Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
waitBat = fso.BuildPath(scriptDir, "run_wait.bat")
runBat = fso.BuildPath(scriptDir, "run_daily.bat")

useRandomDelay = False
For Each arg In WScript.Arguments
    If arg = "--random-delay" Then
        useRandomDelay = True
    End If
Next

' Step 1: Sleep silently in background (window style 0 = hidden) during random delay window.
If useRandomDelay Then
    shell.Run "cmd.exe /c """ & waitBat & """ --random-delay", 0, True
End If

' Step 2: Launch visible console + browser window when actual execution starts (window style 1 = normal).
shell.Run "cmd.exe /c """ & runBat & """", 1, True
