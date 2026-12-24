@echo off
rem Build pgvector v1.0.0 for PostgreSQL 17 (64-bit) with the installed Visual Studio C++ tools, install it, and keep
rem a copy of the three result files with their SHA-256 for another computer (docs/DATABASE.md, section 5).
rem
rem How to run: right-click this file > "Run as administrator" (copying into C:\Program Files needs it).
rem It changes nothing else: no database is touched. Afterwards, in pgAdmin as postgres, in the database
rem school_flood_risk:  CREATE EXTENSION vector;
setlocal
set "PGROOT=C:\Program Files\PostgreSQL\17"
set "TAG=v1.0.0"
set "COMMIT=5ffa949c3f286ec8fe3b37ec4c17dd24d2522afc"
set "OUT=%~dp0..\..\data\external\pgvector-%TAG%-pg17-x64"

net session >nul 2>&1 || (echo Please run this file as administrator. & pause & exit /b 1)
if not exist "%PGROOT%\include\server\postgres.h" (echo PostgreSQL 17 development files not found in %PGROOT%. & pause & exit /b 1)
if not exist "%PGROOT%\lib\postgres.lib" (echo %PGROOT%\lib\postgres.lib not found. & pause & exit /b 1)

set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VS=%%i"
if not defined VS (echo Visual Studio with the C++ tools was not found. & pause & exit /b 1)
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" >nul || (echo Could not start the 64-bit compiler. & pause & exit /b 1)

set "WORK=%TEMP%\pgvector-%TAG%"
if exist "%WORK%" rmdir /s /q "%WORK%"
git clone --quiet --depth 1 --branch %TAG% https://github.com/pgvector/pgvector.git "%WORK%" || (pause & exit /b 1)
cd /d "%WORK%"
for /f %%c in ('git rev-parse HEAD') do set "GOT=%%c"
if /i not "%GOT%"=="%COMMIT%" (echo The tag %TAG% points to %GOT%, not the expected %COMMIT%. Stopped. & pause & exit /b 1)

nmake /nologo /F Makefile.win || (echo Build failed. & pause & exit /b 1)
nmake /nologo /F Makefile.win install || (echo Install failed. & pause & exit /b 1)

if not exist "%OUT%" mkdir "%OUT%"
copy /y "%PGROOT%\lib\vector.dll" "%OUT%\" >nul
copy /y "%PGROOT%\share\extension\vector.control" "%OUT%\" >nul
copy /y "%PGROOT%\share\extension\vector--*.sql" "%OUT%\" >nul
> "%OUT%\SHA256.txt" echo pgvector %TAG% commit %COMMIT%, built for PostgreSQL 17 x64
for %%f in ("%OUT%\vector*") do (
  for /f "skip=1 delims=" %%h in ('certutil -hashfile "%%f" SHA256 ^| findstr /v "CertUtil"') do >> "%OUT%\SHA256.txt" echo %%h  %%~nxf
)
type "%OUT%\SHA256.txt"

echo.
echo Done. pgvector %TAG% is installed in %PGROOT%.
echo A copy of the files and SHA256.txt is in data\external\pgvector-%TAG%-pg17-x64 (to install on another computer).
echo Next, in pgAdmin as postgres, database school_flood_risk:  CREATE EXTENSION vector;
pause
