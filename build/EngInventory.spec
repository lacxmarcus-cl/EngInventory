# PyInstaller spec - FOLDER mode (faster start-up, fewer antivirus false positives than --onefile).
# Run from the project root:   pyinstaller --noconfirm --distpath dist --workpath build/work build/EngInventory.spec
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

a = Analysis(
    [os.path.join(ROOT, "run.py")],
    pathex=[ROOT],
    # schema.sql is read at runtime (first-run bootstrap), so it must travel with the program
    datas=[(os.path.join(ROOT, "src", "core", "schema.sql"), os.path.join("src", "core"))],
    hiddenimports=[],
    excludes=["tkinter", "unittest", "pydoc"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="EngInventory",
          console=False,                         # GUI app: no black console window
          # icon=os.path.join(ROOT, "build", "app.ico"),   # <- add your .ico and uncomment
          )
coll = COLLECT(exe, a.binaries, a.datas, name="EngInventory")   # -> dist\EngInventory\EngInventory.exe
