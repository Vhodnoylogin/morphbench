@echo off
rem No arguments: developer build using .NET Framework and Python on PATH.
rem Release: build.cmd "path to Roslyn csc.exe" "path to pinned python.exe".
setlocal
set "BUILD_OUT=%~dp0..\..\..\target\launcher"
if not exist "%BUILD_OUT%" mkdir "%BUILD_OUT%"
set "PY=%~2"
if not defined PY set "PY=python"
"%PY%" -B "%~dp0make-icon.py" --out "%BUILD_OUT%\morphbench.ico" || exit /b 3
set "FLAGS="
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=%WINDIR%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not "%~1"=="" (
    set "CSC=%~1"
    set "FLAGS=/deterministic+"
)
if not exist "%CSC%" (
    echo C# compiler not found: %CSC%
    exit /b 2
)
"%CSC%" %FLAGS% /nologo /optimize+ /codepage:65001 /target:winexe /platform:anycpu ^
    /r:System.Windows.Forms.dll ^
    /win32manifest:"%~dp0..\..\..\development\src\main\launcher\morphbench.manifest" ^
    /win32icon:"%BUILD_OUT%\morphbench.ico" ^
    /out:"%BUILD_OUT%\morphbench.exe" "%~dp0..\..\..\development\src\main\launcher\morphbench.cs"
if errorlevel 1 exit /b %errorlevel%
echo built: %BUILD_OUT%\morphbench.exe
endlocal
