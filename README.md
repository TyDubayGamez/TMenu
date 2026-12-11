<p align="center">
  <img src="Images/icon.png" alt="TMenu icon" width="128">
</p>

<h1 align="center">TMenu</h1>

<p align="center">
  A real-time memory (RTM) tool for <strong>Skate 3</strong> on PS3, built for use with webMAN-MOD's PS3MAPI.
</p>

---

## What is this?

TMenu connects to a PS3 running [webMAN-MOD](https://github.com/aldostools/webMAN-MOD) over your local network and reads/writes Skate 3's memory live while the game is running. It's a from-scratch Python + Qt rebuild of a set of older, separate Skate 3 tools as well as new findings, brought together into one app with a single connection.

## Requirements

- A PS3 running [webMAN-MOD](https://github.com/aldostools/webMAN-MOD) with PS3MAPI enabled, on the same network as your PC
- A copy of Skate 3 running on that PS3
- Windows, if you're using the prebuilt `TMenu.exe`
- Python 3.10+, if you're running from source

## Getting started

1. Boot Skate 3 on your PS3, with webMAN-MOD's PS3MAPI enabled.
2. Open TMenu on your PC (same network as the PS3).
3. On the **CONNECTION** tab, type in your PS3's IP address and hit **CONNECT**. This connects to the PS3 and attaches to the running game in one step — if Skate 3 isn't running yet, it'll tell you to boot it first, but the connection itself stays up so you can just hit CONNECT again once it is.
4. Once attached, use any of the tabs below — most fields have a **GET** button to read the current value and a **SET**/toggle button to write it back.

## Tabs

- **Connection** — connect to your PS3's IP and attach to the running game
- **Edit Skater** — per-skater (1–5) editing: RGB colors, RGB swapping, body/face sliders, stance/style/posture, clothing recipes (including importing straight from a `skater.p` save), an **Assets** editor, a **Texture Uploading** tool, a **CFSS** importer, clothing lock, graphics, invisible parts, gender, team & player names
- **Challenge** — **Party Play** (Better Party Play, 1 Player Party Play) and **Timers** (bail/ragdoll/HoM/S.K.A.T.E./1up/spot-battle timers; leave a box empty and SET writes the vanilla default)
- **Toggleables** — on-board, off-board, environment, and misc gameplay toggles (see [Toggleables](#toggleables) below)
- **Adjustables** — global values like ollie height, jump height, and plant height
- **Visuals** — transparency, field of view, fog color/density/distance, HUD score multiplier, exposure, and more
- **Park** — edit the RGB grid for custom park pieces, editor border controls, and (**Open World** subtab) Park Editor / Object Dropper / Park Saving for free-roam
- **Online** — challenge editing, server options, online toggleables, and a player list
- **Save** — difficulty and stats editing
- **Misc** — debug camera and animation debug
- **Binds** — assign system-wide keyboard hotkeys to almost any toggle or value in the app, so they work even while the game window has focus
- **Settings** — theming (with your own `theme.json`), config export/import, reset everything to defaults, and restart

Most tabs also have an **export/import**, so you can save your setup (a config, a skater recipe, your binds, a theme) to a file and load it again later — these save into their own folder next to the app (`config/`, `recipes/`, `assets/`, `binds/`, `theme/`) the first time you use them.

## Edit Skater: Recipes and Assets

**Recipes subtab**
- **Export** saves the selected skater's recipe to a `.recipe` file. Trailing zero padding is trimmed (one `00` is kept on the end), so exports are only as big as the recipe really is.
- **Import** takes either a `.recipe` file or a **`skater.p`** save file (the file picker only shows `.recipe` and `.p`).
  - Picking a `skater.p` reads out the skaters stored in the save (1 to 5, depending on the save) and **exports them for you** to `recipes/saves/<save name>_<date_time>/skater_1.recipe`, `skater_2.recipe`, and so on. This works even when you're not connected to the PS3.
  - A small window then lets you **import one save skater into any slot (Skater 1-5)**, or **import all of them in one go** (save skater 1 → slot 1, 2 → 2, …).
  - Each recipe is checked before it's offered, so a damaged or unreadable entry is skipped instead of being written to the game.

**Default Recipes** (right of Recipes) — pick a category folder (`Vehicle`, `LivingWorld`, `Marquee`, `MarqueeDLC`), then a recipe from it, then **INJECT** it into the chosen skater slot. The `Default Recipes/` folder sits next to the app; the dropdowns list whatever is in it, so you can add your own folders/`.recipe` files.

**Assets subtab** — a live editor for the pieces (hat, shirt, shoes, board, …) a skater's recipe is made of:
- **Refresh current assets**, then pick one asset (or **All**) from the dropdown.
- **Remove Asset** — removes the selected asset. A skater must always keep at least one.
- **Apply Low Poly** — swaps the main model for the low-poly one. **Fix Crash** — removes the low-poly model from every asset.
- **Add Saved Asset** — adds an asset you saved earlier from this skater or another one.
- **Default Recipes** (third column) — same as the Recipes subtab: pick a skater, a category folder and a recipe, then **INJECT** writes the whole recipe to that skater (the asset list reloads if it's the skater selected in the Editor).
- **Texture Swapper** (third column) — swaps a texture of the asset selected in the Editor for a preset one. **Create-a-Character swapping** works in three picks: the **part** (Arm, Hair, Hat, Pants, ...), then the **material** of that part, then the **texture type** on that material (diffuse, normal, specular, ...). A **Search materials** box above the material list filters it as you type (every word must match, in any order), the open list widens to show full names, and hovering shows the full name. The same swapper also handles Marquee, Vehicle and Living World recipes. The first dropdown is filtered by the recipe type currently in the game: **Marquee**, **Vehicles and Living World** (they share textures) or **Create-a-Character**. Then pick a skater (for Create-a-Character this is the part category - Arm, Hair, Hat, Pants... - and it jumps to the one matching the selected asset) and a texture set (for Create-a-Character: `part / material`). **Channel to replace** picks which channel of the asset changes - diffuse, normal, specular, decal2, ... (the list shows the channels that asset really has) - or **All matching channels**, which replaces every channel the asset and the texture set have in common and skips the rest. **Use this channel of the texture** picks which channel of the preset set to use (it starts on the same channel as the one you're replacing and follows it when you change that, but you can put e.g. the set's specular on the asset's normal). Then press **SWAP TEXTURE**. It also sets the texture-unlock flag to `02` if it isn't already. The presets come from `data/marquee_textures.json`, `livingworld_textures.json`, `vehicles_textures.json` (every channel of every part of the default recipes - rebuild them with `tools/extract_channel_textures.py "path/to/Default Recipes"`) and `data/cas_db.json` (the Create-a-Character database; the `Cost` values were removed from it). The older diffuse-only `*_diffuse.json` files are still read for any skater the new files don't have. The Texture preview below follows the channel you pick.
- **Make Glossy / Remove Glossy** (in the EDITOR action dropdown, then **APPLY**) — points the selected asset's (or **All**'s) normal map at a flat shared one, so the surface has no bumps and reads smooth and shiny. **Remove Glossy** puts back the normal maps TMenu remembers replacing. The texture used depends on the recipe type: Create-a-Character parts use their own; Marquee, Living World and Vehicle recipes share one.
- **Remove Dirty / Restore Dirty** — the same idea for the dirt layer (`decal2`). Works on Create-a-Character and Marquee recipes (only 13 Marquee/MarqueeDLC recipes have a dirt layer), and is refused for anything else.
- **UNDO** (under APPLY) — reverses the last edit made from the Assets subtab or from Texture Uploading, one step at a time (it keeps the last 30). It restores the whole recipe as it was before that edit, so anything else that changed it in between is undone too.
- **Save Current Asset** — saves the selected asset (by name) into the `assets/` folder as a `.json` file you can keep or share.
- **Asset RGB Editor** — **GET** reads an asset's color, **SET** writes it (to one asset or All), and **PICK COLOR** opens the color picker. Assets that have no color yet get one added.

## Edit Skater: Texture Uploading

Put your own picture on a part of a skater, straight into the game.

### How uploads work

TMenu turns whatever you give it into a Skate 3 texture (`.psg`), uploads it, and gets back a link the game can load. You can give it:
- a **picture** — png, jpg, jpeg, bmp, tga or webp
- an Xbox **`.rx2` file** or an **`.rx2` link** (decoded to a picture first; `skate3_web` links work)
- a ready-made **`.psg` file**

Pictures are resized to **Low res (256x128)** or **High res (512x512)** using your chosen **Fit** mode and opacity, converted to a PSG, and uploaded. Every texture is saved to **My Textures** (below) before it uploads, and kept only if the upload succeeds. Uploading needs no console; applying a link to a part does.

### The 5 texture limit (and how links are reused)

A skater's recipe can hold at most **5 different custom textures** (5 different download links). This is a limit of the recipe, not of TMenu. It counts *links*, not parts, so:

- **Only 5 different textures can be used on one skater**, in total, whether they came from UPLOAD, APPLY LINK, EXTRACT or CFSS.
- **The same texture can be reused as many times as you like.** Put one texture on every part, on several parts, or on several channels (diffuse, normal, ...) and the recipe stores **one link** for it and uses one slot, shared by all of them.
- Putting a new picture on a part that already has a custom texture **replaces** it instead of using another slot.
- Hitting the limit never loses anything: the textures you made are still in **My Textures**, they just can't all be on the same skater at once. TMenu tells you when the limit stops something from being applied.

### Extract textures, duplicates and re-rolling

- **EXTRACT TEXTURES** adds textures to My Textures from their links.
  - Paste a PSG link in the link box to extract that one (no console needed), or leave the box empty to extract every custom texture link on the selected skater (needs the console).
  - The **whole recipe** is searched for links, not just its graphics section, so none are missed.
  - Every link found is **compared with the links My Textures already has** (ignoring upper/lower case and a trailing `/`; a link that shows up twice in the recipe counts once). Only links that **aren't there yet** are downloaded and added. The status says how many were found, added, and already there.
  - Extracted textures are filed under the **Extracted** category in My Textures.
  - A skater has at most 5 custom textures (see above), so a recipe gives at most 5 links.
- **Duplicates are not uploaded twice.** If you upload a picture that is identical to one already in My Textures, TMenu reuses that texture's link instead of uploading it again. Only textures saved by this version and later can be matched.
- **REROLL ARENA IDS** gives every custom texture on the selected skater a new texture ID (same resolution kind) and repoints the parts at it, which makes the game fetch the textures again. Use it when a texture doesn't reload properly. It doesn't add textures, so it never runs into the 5 texture limit.

### CFSS (outfit packs)

**EDIT SKATER > CFSS** turns a `.cfss` outfit pack into a skater recipe whose textures load from uploaded links, so the outfit works without anyone having the pack's texture files.

A `.cfss` is just a **renamed zip** holding:
- `ALIAS_SKATER/SKATER.P` — a skater.p save. Its **skater 1** is the outfit's recipe.
- `CHARACTER_TEXTURES/0x<id>.psg` — the outfit's custom textures, which were never uploaded anywhere. Each file is named after the texture id the recipe points at.
- `config.json` (title and description) and `skater.png` (a preview) — optional, shown after loading.

**Steps**
1. **BROWSE** to the `.cfss` (or paste its path) and **LOAD CFSS**. TMenu reads skater 1 out of the pack's skater.p and compares the texture ids in its recipe with the file names in the pack's texture folder. The textures the recipe really uses are listed with the parts they're on. Texture files the recipe doesn't use are left out and not uploaded.
2. **UPLOAD TEXTURES** uploads each texture it found (one sign-in for all of them) and rebuilds the recipe: every place that used one of the pack's textures now loads it from its link. Uploading needs no console. The rebuilt recipe is also saved to `recipes/cfss/<title>.recipe` so you can load it later with RECIPES > IMPORT.
3. **INJECT RECIPE** writes the rebuilt recipe into the chosen skater slot (needs the console; **UNDO** works on it).

**What to know**
- **Every texture is uploaded once and has one link.** If the pack uses a texture on several parts (or in several channels) they all share that one link and one slot. A texture that is already in My Textures (same picture) isn't uploaded again, its link is used.
- **5 texture limit.** The recipe can only hold 5 different custom textures. If a pack has more than that, **all of them are still uploaded** and saved in My Textures (category `cfss`), but only the first 5 go into the recipe and the rest are left as they were. A **warning** is shown when you load the pack and again after the upload, saying how many fit and listing the ones that didn't. You can use the others later from My Textures.
- **Size.** Every texture is **forced to 512x512** before it's uploaded (nearly all of them are squares). The only exception is a **256x128** texture, or one of that 2:1 shape, which stays low res (256x128). A texture already at its size is left untouched. Resizing needs Windows and the `tools` folder like normal uploads; if a texture can't be resized it's uploaded as it is and a warning says so.
- **Where they go.** The textures are saved in **My Textures** under the **cfss** category (named `<pack title> - <part>`), and the **MY TEXTURES (CFSS)** button on the tab opens My Textures on that category.

### Upload server and thanks

Uploads go to the Skate 3 Blaze server made by **Wispp**: <https://github.com/skate6743/Skate3BlazeServer>. Wispp gave me permission to use his server for TMenu's uploader, so please **thank him**, and go star his repo.

### Content rules and responsibility

**Do not upload NSFW content to the server.** I am not responsible for what users upload or for anything that happens as a result of it. Uploads are your own responsibility.

### My Textures

Every texture is filed in one of three **categories**, picked with the **category** dropdown (next to the name / resolution / date filters):
- **Extracted** — pulled from a link with EXTRACT TEXTURES.
- **cfss** — uploaded from a `.cfss` pack on the CFSS tab.
- **Uploaded** — your own pictures, `.rx2` and `.psg` files from TEXTURE UPLOADING.

Textures saved by an older version are sorted into Extracted or Uploaded automatically. The details panel shows a texture's category and, for cfss textures, which pack it came from.

Every texture you upload is listed in **MY TEXTURES**. Open it from the uploader to see thumbnails, filter them (name, resolution, date) and sort them. For each one you can **USE LINK** (fills the link box, then **APPLY LINK** on a part), **COPY LINK**, or **DELETE** it. Files live in `uploaded textures/` and the list is in `data/uploaded_textures.json`. It works without the console. Details are below.

### Steps


1. **Target** — pick the skater, **REFRESH PARTS**, then the part and the texture channel (**diffuse** is the colour texture).
2. **Texture** — **BROWSE** to a picture (png, jpg, bmp, tga, webp) — or an Xbox **`.rx2` file** (BROWSE works for it too) or **`.rx2` link** pasted into the box (TMenu reads/downloads it and decodes the texture to a picture first; `skate3_web` links work) — choose **Low res (256x128)** or **High res (512x512)** and a **Fit** mode for pictures that aren't already that size — **Fit (whole picture)** keeps the proportions and pads the empty space with transparency, **Fill (crop to cover)** keeps the proportions, covers the whole texture and crops the overflow from the centre, **Normal (stretch)** stretches the picture to the exact size — and the opacity. A picture that is already the exact size is left untouched in every mode.
   - **UPLOAD** converts the picture and uploads it. It **doesn't need the console** — the link appears in the box and is saved (see below).
   - **UPLOAD & APPLY** does the same and then points the chosen part at the link. **Applying needs the console**, so connect and attach first.
3. **APPLY LINK** does just the apply step for a texture link you already have (needs the console).
   **MY TEXTURES** opens a window with every texture you've made (see below).
4. **UNDO** reverses the last change.

Notes:
- **My Textures** — every texture is saved before it uploads: its `.psg` and a preview go in the **`uploaded textures/`** folder next to the app and it's listed in **`data/uploaded_textures.json`** (a **name** taken from the picture's file name without its extension, e.g. `My Logo.png` → `My Logo`, repeats get `(2)`, `(3)`…; plus the link, file, resolution, opacity, dates, and the original `rx2_link` for RX2 uploads). The **MY TEXTURES** window shows them as thumbnails and you can filter by name, resolution and date (today / 7 days / 30 days / year), and sort them. Pick one for **USE LINK** (puts its link in the Texture link box, then APPLY LINK on a part), **COPY LINK**, or **DELETE** (also removes its saved files). Uploading a **`.psg`** or **`.rx2`** turns it back into a picture for the preview (PSGs are read as 256x128 / 512x512 DXT textures and their resolution is filled in). The details show **Opacity** (what you chose when making it; "not set" for a ready-made PSG/RX2) and the **Average alpha across the image**, each shown as a percent and a value out of 255. The **Alpha: Original / 255** dropdown changes the previews: Original shows them with the alpha they were saved with (so a 10% texture looks faint), 255 shows every preview fully opaque (transparent areas show whatever colour is stored under them, usually black). Only textures that uploaded successfully are kept - if an upload fails, its saved files are removed again. None of this needs the console.
- **Texture Preview** (optional) — the **TEXTURE PREVIEW** button opens a window that shows a picture of each part's **diffuse** texture (or every channel with the **All channels** view) for Marquee, MarqueeDLC, Living World, Vehicle and Create-a-Character (`cas_db`) skaters. Refresh the skater's parts first, set the **Texture source**, press **SAVE** then **LOAD**. The textures come from <https://github.com/TyDubayGamez/Skate-3-Textures/tree/main/tx>, a resource for finding Skate 3 textures; set the **Texture source** to that link (or to a local copy of that folder) and TMenu turns the GitHub `tree` link into its raw link for you. Textures are looked up by id as `0x<ID>.png` (also without `0x`, and `.psg`, which is converted). A part whose texture was **swapped for a custom link** shows that custom picture instead (the copy from MY TEXTURES if it's there, otherwise downloaded from the link) and is tagged *(custom)*. Pictures are cached in `data/texture_cache/` (**CLEAR CACHE** empties it); the source and view are saved in `data/texture_preview.json`. The same preview is also on **EDIT SKATER > ASSETS**, in its own **Texture Preview** box under the Editor: turn on the **Texture preview** switch (off by default) to see the selected asset's current texture (left, tagged custom if it was swapped) next to the preset texture you're about to swap to (right). The **Alpha 255** switch, which appears with it and is also optional, shows the pictures fully opaque. It uses the same Texture source as the TEXTURE PREVIEW window.
- A recipe can hold **5 different texture links**, but one texture can be used on as many parts as you like: applying a link the recipe already has just points the part at it (no extra slot).
- Pick a single part, or **All parts** to put the texture on every part of the skater; parts without the chosen channel are skipped (the status line says how many).
- **REFRESH PARTS** (and the Assets tab's **REFRESH CURRENT ASSETS**) show the skater's ID, the recipe's name such as `big_black` or `cas_db`. A recipe holds at most **5** custom textures; putting a new picture on a part that already has one replaces it instead of using another slot.
- Adding a custom texture removes the low-poly models from the recipe's parts (as the Texture Tool does) so the texture shows at every distance.
- The upload uses a built-in upload account, so nobody has to sign in. The account can only be signed in once at a time, so if someone else is uploading at that moment TMenu waits and retries for a short while.
- Converting a picture needs Windows and the **`tools`** folder (nvcompress / PsgCliTool) next to `TMenu.exe`; `build.bat` copies it for you. When running from source it's the `tools/` folder in the repo.
- To change the built-in account, run `python tools_dev/make_upload_creds.py` from the repo folder (it rewrites the encrypted block in `tabs/edit_skater/upload_creds.py`). It is not shipped in the exe.

Every asset edit reads the recipe fresh from the game, changes only the bytes it needs to, writes it back, and reads it again to confirm.

## Challenge tab

- **Party Play** — *Better Party Play* is a normal on/off toggle (it used to live under Toggleables > Misc). *1 Player Party Play* is a one-way button, not a toggle: press it on the Party Play player-amount screen **without changing your selection**, then press X in-game.
- **Timers** — Ragdoll Settled Timer, Hall Of Meat Timer, Ragdoll Settle Time, S.K.A.T.E. Timer, 1up Timer, Hall Of Meat Challenge Timer and 15 Second Spot Battle Timer. Each is a float field with GET/SET; an empty box falls back to the greyed-out vanilla default. They're included in SAVE CONFIG / RESET EVERYTHING and can be bound in BINDS.

## Toggleables

Each toggle is a button that flips a patch on or off (the button is bold while it's on). Every toggle can also be bound to a hotkey in **Binds**.

**On Board**
- **No Fall Damage**, **Footplant Forever**, **No Footplant Damage**, **No Air Timer**
- **No Speed Cap** — removes the skater's top speed limit.
- **Tally's No Fall™** — the full No Fall set in one button: it removes fall damage, the air timer and the speed cap, and removes the fall limit. It shares addresses with **No Air Timer** and **No Speed Cap**, so turning it on or off also changes those two patches. Their buttons won't show the new state until you refresh or reattach.

**Off Board** — Walk In Air, No HoM Timer

**Environment** — No Peds & Traffic, Mute Environment

**Misc**
- **Unlock All**, **Walk / Skate Out Of Bounds**
- **Set Marker Anywhere** — lets you place the marker anywhere.

## EBOOT (No Crash EBOOT)

The `EBOOT/` folder holds a modified `EBOOT.BIN` for Skate 3 (`EBOOT/EBOOT.BIN`). It's a **no crash EBOOT**: if you desync online, it protects you from the crash, so you stay in the game instead of being kicked out.

To use it, replace the game's `EBOOT.BIN` with this one. **Back up your original `EBOOT.BIN` first**, so you can put it back if you need to.

TMenu doesn't need the no crash EBOOT to run. It's optional, but recommended if you play online. See the disclaimer below: using TMenu online can still desync you from other players.

## Project layout

```
TMenu/
  app.py            entry point
  core/             connection, PS3MAPI, settings, config save/load, shared paths
  ui/               Metro widget kit, color picker, shared field widgets
  tabs/             one module per tab (+ *_data.py for its addresses)
    challenge/      CHALLENGE tab
    edit_skater/    EDIT SKATER tab, recipe/asset logic, Default Recipes picker,
                    texture uploading + My Textures, and the CFSS importer (cfss_import.py / cfss_tab.py)
    binds/          BINDS tab and keyboard hooks
  data/             settings/theme/challenge JSONs
  Default Recipes/  shipped default recipes (one subfolder per category)
  build/            build.bat, version files, icon
  _legacy/          unused modules kept for reference
EBOOT/
  EBOOT.BIN         no crash EBOOT (protects you from the crash if you desync online)
```

## Running from source

```
pip install -r requirements.txt
python app.py
```

## Building your own TMenu.exe

Building a `.exe` has to be done on Windows (PyInstaller can't cross-compile).

1. Install Python 3.10+ on Windows ([python.org](https://www.python.org), tick "Add to PATH" during install).
2. Copy this folder onto your Windows machine.
3. Run **`build.bat`**. It'll ask for a version number — type one (e.g. `15.2.0`) or press Enter to reuse the last one used.
4. When it finishes, everything you need is in the new **`dist/`** folder: `TMenu.exe`, a `data/` folder (`settings.json`, `theme.json`, `challenge_keys.json`, `challenge_types.json`, `Animation_AoBs.json`, the `*_diffuse.json` and `*_textures.json` lists and `cas_db.json`), a `Default Recipes/` folder and a `tools/` folder — keep those next to the exe, since the app reads/writes them at runtime.

## Disclaimer

This project is unofficial and unaffiliated with EA/Black Box, Sony, or Skate 3's developers. Using it while online can cause desync issues between you and other players. Do not abuse this!

The texture uploader relies on a server made by Wispp and used with his permission. Don't upload NSFW content; I'm not responsible for what users upload.
