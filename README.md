# Libre Art

Agents make game art here: characters with animations, layered scenes, items,
seamless grounds and effects, all true pixel art. The app has three screens: the
gallery, New art, and one page an artwork. LibreSprite (1.3) works unseen: it runs
the agents' drawing scripts and exports the files.

How a picture is made: each artwork has one confined chat (its brief is
`artist.md`) with two tools.

- `libresprite_paint` (`server/paint.py`): the owner's ChatGPT connection paints
  (Codex's image tool, no extra charge), then the free agent-sprite-forge kit
  reads the painting back as real pixels, one colour a square, at an exact
  height, and keeps every drawing of an animation the same size, on the same
  feet and in the same colours. Artists sit in a locked room without an image
  tool, so the service paints for them. Up to six paintings run at once.
- `libresprite_draw` (`server/studio.py`): runs a script inside LibreSprite with
  the helpers in `server/draw.js`, for exact corrections.

Artworks live in the app's storage under `art/<id>/`; the header of
`server/studio.py` lists the files. "Download for your game" is a zip with the layered
`.ase`, a sheet with Aseprite-style JSON (Phaser `load.aseprite`, Godot and Unity
importers), single frames, layers and GIFs.

- `server/setup.py` puts LibreSprite and the free kits into `/data/libresprite`, all pinned.
  Kits: agent-sprite-forge (MIT, 0x0funky) and pixelfx (MIT, Patch, 244 effects;
  their licence text goes into every pack that uses one as `CREDITS.txt`).
- `server/jail.py` locks LibreSprite into `/data/libresprite/jail` as an
  unprivileged user (needs `sudo`).
