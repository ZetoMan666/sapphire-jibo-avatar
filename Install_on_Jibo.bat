@echo off
:: Sapphire Avatar for Jibo, for Windows 10 and 11. Double-click it, or run:
::   Install_on_Jibo.bat <robot ip> [check|apply|undo] [address of the computer with Sapphire]
setlocal
set "RC=1"
cd /d "%~dp0"
where ssh >nul 2>nul
if errorlevel 1 (
  echo The Windows "OpenSSH Client" is missing. Add it in Settings, System, Optional features.
  goto end
)
if not exist robot\sapphire-avatar.tar.gz (
  echo robot\sapphire-avatar.tar.gz is missing. Unzip the whole folder first, then run this file again.
  goto end
)
set "JIP=%~1"
set "JCMD=%~2"
set "JPC=%~3"
if "%JIP%"=="" set /p "JIP=Jibo's IP address: "
if "%JIP%"=="" goto end
if not "%JCMD%"=="" goto run
if not "%~1"=="" set "JCMD=check"
if not "%JCMD%"=="" goto run
echo.
echo   check = look only, changes nothing
echo   apply = install or update the Sapphire Avatar skill
echo   undo  = take the skill off again
echo.
set "JCMD=check"
set /p "JCMD=Type check, apply or undo [check]: "
:run
if /i "%JCMD%"=="check" set "JCMD=check" & goto go
if /i "%JCMD%"=="apply" set "JCMD=apply" & goto go
if /i "%JCMD%"=="undo" set "JCMD=undo" & goto go
echo Unknown command: %JCMD%
goto end
:go
echo.
echo Connecting to %JIP%. Type the robot's root password when asked (nothing shows while you type).
set "D=/tmp/jibo-avatar-install"
ssh root@%JIP% "rm -rf %D%; mkdir %D% && gzip -dc | tar xf - -C %D% && sh %D%/install.sh %JCMD% %JPC%; R=$?; rm -rf %D%; exit $R" < robot\sapphire-avatar.tar.gz
set "RC=%errorlevel%"
:end
echo.
if "%~1"=="" pause
exit /b %RC%
