@echo off
REM ---------------------------------------------------------------------------
REM build.bat
REM =========
REM Run this ON WINDOWS, from inside this folder (build\ - double-click it, or
REM open a command prompt here and run `build.bat`). PyInstaller cannot
REM cross-compile, so the .exe has to be built on the OS it's meant to run on
REM - hence this being a .bat rather than something Claude could run for you.
REM
REM Repo layout this expects (see this repo's README for the full picture):
REM   <repo root>\app.py                       <- entry point
REM   <repo root>\core\, ui\, tabs\          <- the Python packages app.py imports
REM   <repo root>\data\settings.json, theme.json, challenge_types.json, ...
REM   <repo root>\Default Recipes\<category>\*.recipe
REM   <repo root>\build\  <- this file, TMenu.spec, build_version.py,
REM                          version.txt, version_info.txt, requirements.txt,
REM                          icon.ico
REM
REM What it does:
REM   1. Asks what version number to stamp on this build (or keeps the last
REM      one used if you just hit Enter) and writes it into version_info.txt
REM      via build_version.py (both stay right here in build\)
REM   2. Installs PySide6 / requests / pyinstaller (skips anything already there)
REM   3. Compiles ..\app.py into a single TMenu.exe, with TDG's author/
REM      description/version info baked into the exe's Properties (see
REM      version_info.txt), and icon.ico (if that file exists in this folder)
REM      compressed directly into the exe itself two ways: as the exe's own
REM      file icon (--icon, covers Explorer/shortcuts) and as bundled data the
REM      app reads at startup - into a build\ subfolder inside the bundle, to
REM      match app_paths.resource_path("build", "icon.ico") - to set its
REM      taskbar/alt-tab icon (--add-data). No loose .ico file is copied out
REM      afterward either way.
REM   4. Copies the JSON files the app reads/writes at runtime (incl. cas_db.json and the *_textures.json lists) into a data\
REM      subfolder next to the exe (mirroring this repo's own data\ folder),
REM      so they're editable and persist across runs/updates, and copies the
REM      "Default Recipes" folder and the "tools" folder (nvcompress / PsgCliTool,
REM      used by EDIT SKATER > TEXTURE UPLOADING) next to the exe too (the Default Recipes
REM      pickers in EDIT SKATER > RECIPES / ASSETS read it from there, so you
REM      can add your own .recipe files to it)
REM
REM PyInstaller's own intermediate work folder and the final output both land
REM OUTSIDE build\ (one level up, at the repo root, via --workpath/--distpath
REM below) rather than inside it - build\ here is this repo's checked-in
REM build *tooling*, not a throwaway PyInstaller work directory, and PyInstaller
REM defaults to a folder literally named "build" for its own scratch space,
REM which would otherwise collide with this one.
REM
REM Result: ..\dist\TMenu.exe (icon compressed inside it) + ..\dist\data\ and
REM ..\dist\Default Recipes\ next to it - that whole dist\ folder (created next to build\, not inside it) is
REM the thing to hand out / move around.
REM ---------------------------------------------------------------------------

setlocal enabledelayedexpansion
cd /d "%~dp0"

echo.
echo === Version ===
set "VERSION_INPUT="
set /p VERSION_INPUT="Enter version number (e.g. 15.2.0), or press Enter to keep the current one: "
python build_version.py "%VERSION_INPUT%"
if errorlevel 1 (
    echo.
    echo Couldn't set the version number - see above. Aborting.
    exit /b 1
)

echo.
echo === Installing build dependencies ===
python -m pip install --upgrade pip >nul
pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo pip install failed - see above. Aborting.
    exit /b 1
)

echo.
echo === Cleaning previous build ===
if exist ..\_pyinstaller_work rmdir /s /q ..\_pyinstaller_work
if exist ..\dist rmdir /s /q ..\dist
if exist TMenu.spec del /q TMenu.spec

REM Data files the app reads at runtime. To ship another one, add it here.
set "DATA_FILES=settings.json theme.json challenge_keys.json challenge_types.json Animation_AoBs.json marquee_diffuse.json livingworld_diffuse.json vehicles_diffuse.json cas_db.json marquee_textures.json livingworld_textures.json vehicles_textures.json"
REM Also bundle them inside the exe: the app re-creates any that are missing from data\ next to it.
set "DATA_FLAGS="
for %%F in (%DATA_FILES%) do (
    if exist "..\data\%%F" (
        set "DATA_FLAGS=!DATA_FLAGS! --add-data ..\data\%%F;data_defaults"
    ) else (
        echo ERROR: ..\data\%%F not found. Aborting.
        exit /b 1
    )
)

echo.
echo === Compiling TMenu.exe ===
set "ICON_FLAG="
set "ADDDATA_FLAG="
if exist icon.ico (
    set "ICON_FLAG=--icon icon.ico"
    REM Also bundles icon.ico as data inside the exe itself (separate from
    REM --icon above, which only sets the exe's own file icon) so app.py can
    REM load it at runtime and set it as the window icon - needed for it to
    REM show up in the taskbar/alt-tab, since a frameless window has no
    REM native title bar for Windows to otherwise pull an icon from. Landed at
    REM "build\icon.ico" inside the bundle to match app_paths.resource_path's
    REM lookup ("build", "icon.ico") - see app.py's WINDOW_ICON_PATH.
    set "ADDDATA_FLAG=--add-data icon.ico;build"
) else (
    echo No icon.ico found in this folder - building without a custom exe icon.
)
pyinstaller --onefile --windowed --name TMenu --version-file version_info.txt ^
    --workpath ..\_pyinstaller_work --distpath ..\dist ^
    %ICON_FLAG% %ADDDATA_FLAG% !DATA_FLAGS! ..\app.py
if errorlevel 1 (
    echo.
    echo PyInstaller build failed - see above. Aborting.
    exit /b 1
)

echo.
echo === Copying runtime JSON files next to the exe ===
if not exist ..\dist\data mkdir ..\dist\data
for %%F in (%DATA_FILES%) do (
    if exist "..\data\%%F" (
        copy /y "..\data\%%F" ..\dist\data\ >nul
    ) else (
        echo WARNING: ..\data\%%F not found - it will be missing from dist\data.
    )
)
echo.
echo Files now in dist\data:
dir /b ..\dist\data

echo.
echo === Copying Default Recipes next to the exe ===
if exist "..\Default Recipes" (
    xcopy "..\Default Recipes" "..\dist\Default Recipes" /e /i /y >nul
) else (
    echo WARNING: "..\Default Recipes" folder not found - the Default Recipes pickers will be empty.
)
echo.
echo === Copying tools (texture uploader helpers) next to the exe ===
if exist "..\tools" (
    xcopy "..\tools" "..\dist\tools" /e /i /y >nul
) else (
    echo WARNING: "..\tools" folder not found - TEXTURE UPLOADING will not be able to convert pictures.
)
REM challenge.json isn't copied anymore - CHALLENGES export/import now go
REM through a Save/Open dialog into a challenge\ folder instead of one fixed
REM file, so there's no single fixed challenge.json for the app to read.

echo.
echo === Done ===
echo ..\dist\TMenu.exe is ready (icon.ico compressed into the exe itself, not
echo a loose file), with a data\ folder (settings.json / theme.json /
echo cas_db.json / *_textures.json / challenge*.json / etc), a "Default Recipes" folder and a
echo "tools" folder sitting next to it. Hand out the
echo whole dist\ folder
echo together - it's created next to build\, not inside it.
endlocal
