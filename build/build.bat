@echo off
REM One-command build on Windows (run from the project root):  build\build.bat
python -m pip install -r requirements-dev.txt || goto :fail
python -m unittest discover -s tests -t . || goto :fail
pyinstaller --noconfirm --distpath dist --workpath build\work build\EngInventory.spec || goto :fail
echo.
echo PyInstaller done: dist\EngInventory\EngInventory.exe
where ISCC >nul 2>nul && ISCC build\EngInventory.iss || echo Inno Setup (ISCC.exe) not on PATH - open build\EngInventory.iss in the Inno Setup compiler.
exit /b 0
:fail
echo BUILD FAILED
exit /b 1
