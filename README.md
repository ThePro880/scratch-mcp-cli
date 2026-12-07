Scratch-mcp-cli (v1.0.0)



MCP server compatible with Gemini CLI for creating, editing, and inspecting Scratch 3.0 and TurboWarp (.sb3) projects directly from the terminal.



Includes 51 tools to build vector and pixel art sprites, pen-stamp text engines, RPG dialog systems, coin shops, save-code serialization, enemy AI, 8-bit sound effects, chiptune melodies, local/cloud multiplayer, and a live-reload browser bridge for TurboWarp.



What it can do



\- Blocks and extensions: supports all Scratch 3.0 blocks (motion, looks, sound, control, sensing, operators, variables, lists, broadcasts, and My Blocks with warp mode), plus official extensions (pen, music, text2speech, translate, videoSensing, makeymakey, microbit, etc.) and custom TurboWarp extensions.

\- Art, text, and UI: SVG sprite creation, pixel art from ASCII grids, A-Z/0-9 pen-stamp text engine, interactive buttons (normal and hover states), progressive health bars, screen fade transitions, gradient backdrops, and level tilemaps.

\- RPG and gameplay systems: typewriter RPG dialog boxes, coin shops with inventory lists, save-code generators/loaders, enemy AI (chase, patrol, turret), costume animators, keyboard movement (4-way, tank, platformer), clone spawners, smooth camera, and FPS counter.

\- Retro audio: built-in 8-bit sound synthesizer (jump, coin, laser, explosion, hit, powerup, blip) and multi-note chiptune melodies in .wav format without external libraries.

\- Multiplayer: ready-to-use local 2-player mode (WASD vs arrow keys) or online multiplayer using real Scratch cloud variables (☁).

\- Live reload bridge and inspection: local HTTP bridge + TurboWarp userscript to reload .sb3 changes automatically, script reader, grid auto-layout, unused asset cleaner, project merger, validator, and automatic backups (.bak).



Requirements



\- Python 3.10 or higher

\- fastmcp

\- Gemini CLI



Installation



1\. Download or clone this repository:

&#x20;  git clone https://github.com/ThePro880/Scratch-mcp-cli.git

&#x20;  cd Scratch-mcp-cli



2\. Install the dependency:

&#x20;  pip install -r requirements.txt



3\. Optional - generate sample .sb3 projects in the examples folder:

&#x20;  python generate\_examples.py



Gemini CLI Setup



Open your global config file (C:\\Users\\YOUR\_USER\\.gemini\\settings.json) and add Scratch-mcp-cli under mcpServers:



{

&#x20; "mcpServers": {

&#x20;   "Scratch-mcp-cli": {

&#x20;     "command": "python",

&#x20;     "args": \[

&#x20;       "C:\\\\path\\\\to\\\\your\\\\folder\\\\Scratch-mcp-cli\\\\server.py"

&#x20;     ]

&#x20;   }

&#x20; }

}



Restart Gemini CLI and run /mcp to confirm the server loaded with all 51 tools.



Live Reload Bridge for TurboWarp (Optional)



1\. Install bridge\_userscript.js in Tampermonkey or Violentmonkey for https://turbowarp.org/.

2\. Ask Gemini CLI to call start\_live\_reload\_bridge.

3\. Open TurboWarp in your browser; every time Gemini CLI saves an .sb3 file, it reloads automatically.



Example Prompts



\- Use Scratch-mcp-cli to create rpg\_game.sb3 at 60 FPS in TurboWarp, add a tilemap village backdrop, a pixel art hero with 4-way movement and costume animation, an RPG dialog box, a coin shop with Sword and Shield, a save-code system, and screen fade transitions.

\- Create pen\_text\_demo.sb3, build a TextEngine sprite with pen\_stamp custom block, and draw SCORE 100 on the stage.

\- Create online\_arena.sb3 with cloud multiplayer for Player1 and Player2, plus a turret Enemy AI.



How to Open Generated Projects



1\. Go to https://turbowarp.org/ or https://scratch.mit.edu/

2\. Click File -> Load from your computer.

3\. Select the generated .sb3 file (or use the Live Reload Bridge on TurboWarp).

