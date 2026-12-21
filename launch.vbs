Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = baseDir & "\.venv\Scripts\pythonw.exe"

If Not fso.FileExists(pythonw) Then
    MsgBox "仮想環境 (.venv) が見つかりません。README.md の手順をご確認ください。", vbCritical, "コンビニ印刷用PDFツール"
    WScript.Quit 1
End If

shell.CurrentDirectory = baseDir
shell.Run """" & pythonw & """ -m src.main", 0, False
