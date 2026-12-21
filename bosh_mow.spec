# The build of the app as a Windows program, with PyInstaller:
#     cd frontend ; npm run build ; cd ..
#     pyinstaller bosh_mow.spec --noconfirm
# It makes dist\Bosh mow\, with Bosh mow.exe and _internal\, what it needs: Python,
# the libraries, the built interface, the prompts, the migrations and the icon.

from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata

ROOT = Path(SPECPATH)
PACKAGE = ROOT / "backend" / "bosh_mow"
ICON = PACKAGE / "icon.ico"

if not (ROOT / "frontend" / "dist" / "index.html").is_file():
    raise SystemExit("frontend/dist is missing: run `npm run build` in frontend/ first.")

analysis = Analysis(
    [str(PACKAGE / "__main__.py")],
    pathex=[str(ROOT / "backend")],
    datas=[
        (str(ROOT / "frontend" / "dist"), "frontend/dist"),
        (str(ROOT / "prompts"), "prompts"),
        (str(PACKAGE / "db" / "migrations"), "bosh_mow/db/migrations"),
        (str(ICON), "bosh_mow"),
        *copy_metadata("bosh-mow"),  # its version, read by bosh_mow.__version__
    ],
)
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="Bosh mow",
    icon=str(ICON),
    console=False,  # a window, no console
)
COLLECT(exe, analysis.binaries, analysis.datas, name="Bosh mow")
