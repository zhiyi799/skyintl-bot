@echo off
rem Windows 一键自检
cd /d %~dp0
python tests\test_proto.py
if errorlevel 1 exit /b 1
python tests\test_wing_buffs.py
if errorlevel 1 exit /b 1
python tests\test_qq_e2e.py
