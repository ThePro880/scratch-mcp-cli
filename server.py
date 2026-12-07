import json
import os
import io
import math
import wave
import copy
import time
import struct
import shutil
import threading
import uuid
import zipfile
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from fastmcp import FastMCP

mcp = FastMCP("Scratch-mcp-cli")

DEFAULT_OUTPUT_DIR = ""
LAST_SAVED_SB3 = ""
LAST_SAVED_TS = 0.0
BRIDGE_SERVER_STARTED = False

OFFICIAL_EXTENSIONS = {
    "pen": "Pen (Lápiz) — opcodes: pen_clear, pen_stamp, pen_penDown, pen_penUp, pen_setPenColorToColor, pen_changePenSizeBy, pen_setPenSizeTo",
    "music": "Music (Música) — opcodes: music_playDrumForBeats, music_restForBeats, music_playNoteForBeats, music_setInstrument, music_setTempo",
    "text2speech": "Text to Speech (Texto a voz) — opcodes: text2speech_speakAndWait, text2speech_setVoice, text2speech_setLanguage",
    "translate": "Translate (Traducir) — opcodes: translate_getTranslate, translate_getViewerLanguage",
    "videoSensing": "Video Sensing (Sensor de video) — opcodes: videoSensing_whenMotionGreaterThan, videoSensing_videoOn, videoSensing_videoToggle, videoSensing_setVideoTransparency",
    "makeymakey": "Makey Makey — opcodes: makeymakey_whenMakeyKeyPressed, makeymakey_whenCodePressed",
    "microbit": "micro:bit — opcodes: microbit_whenButtonPressed, microbit_displaySymbol, microbit_displayText",
    "ev3": "LEGO MINDSTORMS EV3 — opcodes: ev3_motorTurnClockwise, ev3_beep",
    "boost": "LEGO BOOST — opcodes: boost_motorOnFor, boost_setLightHue",
    "wedo2": "LEGO WeDo 2.0 — opcodes: wedo2_motorOnFor, wedo2_setLightHue",
    "gdxfor": "Go Direct Force & Acceleration — opcodes: gdxfor_whenGesture, gdxfor_getForce"
}

NOTE_FREQS = {
    "C3": 130.81, "D3": 146.83, "E3": 164.81, "F3": 174.61, "G3": 196.00, "A3": 220.00, "B3": 246.94,
    "C4": 261.63, "D4": 293.66, "E4": 329.63, "F4": 349.23, "G4": 392.00, "A4": 440.00, "B4": 493.88,
    "C5": 523.25, "D5": 587.33, "E5": 659.25, "F5": 698.46, "G5": 783.99, "A5": 880.00, "B5": 987.77,
    "C6": 1046.50, "R": 0.0
}


def _resolve_path(filepath: str) -> str:
    if DEFAULT_OUTPUT_DIR and not os.path.isabs(filepath) and os.path.dirname(filepath) == "":
        return os.path.join(DEFAULT_OUTPUT_DIR, filepath)
    return filepath


def _uid() -> str:
    return uuid.uuid4().hex[:16]


def _md5(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def _create_default_svg(color: str = "#4C97FF", shape: str = "circle") -> bytes:
    if shape == "square":
        svg = f'<svg version="1.1" width="100" height="100" viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg"><rect x="10" y="10" width="80" height="80" fill="{color}" stroke="#000" stroke-width="3"/></svg>'
    elif shape == "triangle":
        svg = f'<svg version="1.1" width="100" height="100" viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg"><polygon points="50,10 90,90 10,90" fill="{color}" stroke="#000" stroke-width="3"/></svg>'
    else:
        svg = f'<svg version="1.1" width="100" height="100" viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg"><circle cx="50" cy="50" r="40" fill="{color}" stroke="#000" stroke-width="3"/></svg>'
    return svg.encode("utf-8")


def _auto_backup(filepath: str):
    if os.path.exists(filepath):
        shutil.copy2(filepath, f"{filepath}.bak")


def _load_sb3(filepath: str):
    filepath = _resolve_path(filepath)
    assets = {}
    with zipfile.ZipFile(filepath, "r") as z:
        project_data = json.loads(z.read("project.json").decode("utf-8"))
        for name in z.namelist():
            if name != "project.json":
                assets[name] = z.read(name)
    return project_data, assets


def _save_sb3(filepath: str, project_data: dict, assets: dict, backup: bool = True):
    global LAST_SAVED_SB3, LAST_SAVED_TS
    filepath = _resolve_path(filepath)
    parent = os.path.dirname(filepath)
    if parent:
        os.makedirs(parent, exist_ok=True)
    if backup:
        _auto_backup(filepath)
    with zipfile.ZipFile(filepath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.json", json.dumps(project_data, indent=2))
        for name, content in assets.items():
            z.writestr(name, content)
    LAST_SAVED_SB3 = os.path.abspath(filepath)
    LAST_SAVED_TS = time.time()


def _get_target(project_data: dict, name: str):
    return next((t for t in project_data["targets"] if t["name"] == name), None)


def _generate_wav_bytes(preset: str = "jump", frequency: float = 440.0, duration: float = 0.3) -> tuple[bytes, int]:
    sample_rate = 22050
    num_samples = max(1, int(sample_rate * duration))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        seed = 12345
        for i in range(num_samples):
            t = i / sample_rate
            progress = i / num_samples
            env = max(0.0, 1.0 - progress)

            if preset == "jump":
                freq = 220.0 + 520.0 * progress
                val = 1.0 if math.sin(2 * math.pi * freq * t) >= 0 else -1.0
            elif preset == "coin":
                freq = 987.77 if progress < 0.25 else 1318.51
                val = 1.0 if math.sin(2 * math.pi * freq * t) >= 0 else -1.0
            elif preset == "laser":
                freq = 1100.0 * (1.0 - 0.85 * progress)
                val = 2.0 * ((freq * t) % 1.0) - 1.0
            elif preset == "explosion":
                seed = (1103515245 * seed + 12345) & 0x7FFFFFFF
                val = (seed / 0x7FFFFFFF) * 2.0 - 1.0
                env = (1.0 - progress) ** 1.8
            elif preset == "hit":
                seed = (1103515245 * seed + 12345) & 0x7FFFFFFF
                noise = (seed / 0x7FFFFFFF) * 2.0 - 1.0
                tone = math.sin(2 * math.pi * 130.0 * (1.0 - 0.5 * progress) * t)
                val = 0.5 * noise + 0.5 * tone
            elif preset == "powerup":
                step = int(progress * 6)
                freq = 330.0 * (1.15 ** step)
                val = 1.0 if math.sin(2 * math.pi * freq * t) >= 0 else -1.0
            elif preset == "blip":
                freq = 660.0
                val = 1.0 if math.sin(2 * math.pi * freq * t) >= 0 else -1.0
            else:
                val = math.sin(2 * math.pi * frequency * t)

            sample = int(max(-1.0, min(1.0, val * env * 0.75)) * 32767)
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return buf.getvalue(), num_samples


def _compile_node(node: dict, blocks_store: dict, parent_id: str | None, top_level: bool = False, x: int = 50, y: int = 50) -> str:
    block_id = node.get("id") or _uid()
    is_shadow = bool(node.get("shadow", False))

    compiled_fields = {}
    for f_name, f_val in node.get("fields", {}).items():
        if isinstance(f_val, list):
            compiled_fields[f_name] = f_val
        else:
            compiled_fields[f_name] = [str(f_val), None]

    compiled_inputs = {}
    for inp_name, inp_val in node.get("inputs", {}).items():
        if isinstance(inp_val, list):
            compiled_inputs[inp_name] = inp_val
        elif isinstance(inp_val, (int, float)):
            compiled_inputs[inp_name] = [1, [4, str(inp_val)]]
        elif isinstance(inp_val, str):
            if inp_val.startswith("#") and len(inp_val) == 7:
                compiled_inputs[inp_name] = [1, [9, inp_val]]
            else:
                compiled_inputs[inp_name] = [1, [10, inp_val]]
        elif isinstance(inp_val, dict):
            if "opcode" in inp_val:
                child_id = _compile_node(inp_val, blocks_store, block_id, top_level=False)
                if inp_val.get("shadow", False):
                    compiled_inputs[inp_name] = [1, child_id]
                elif inp_name in ("CONDITION", "OPERAND", "OPERAND1", "OPERAND2") and inp_val["opcode"].startswith(("sensing_", "operator_")):
                    compiled_inputs[inp_name] = [2, child_id]
                else:
                    compiled_inputs[inp_name] = [3, child_id, [10, ""]]
            else:
                t = inp_val.get("type", "string")
                if t == "number":
                    compiled_inputs[inp_name] = [1, [4, str(inp_val.get("value", 0))]]
                elif t == "color":
                    compiled_inputs[inp_name] = [1, [9, str(inp_val.get("value", "#FF0000"))]]
                elif t == "broadcast":
                    compiled_inputs[inp_name] = [1, [11, inp_val["name"], inp_val["id"]]]
                elif t == "variable":
                    compiled_inputs[inp_name] = [3, [12, inp_val["name"], inp_val["id"]], [10, ""]]
                elif t == "list":
                    compiled_inputs[inp_name] = [3, [13, inp_val["name"], inp_val["id"]], [10, ""]]
                elif t == "shadow_menu":
                    menu_node = {
                        "opcode": inp_val["opcode"],
                        "fields": inp_val.get("fields", {}),
                        "shadow": True
                    }
                    child_id = _compile_node(menu_node, blocks_store, block_id, top_level=False)
                    compiled_inputs[inp_name] = [1, child_id]
                elif t == "boolean_block":
                    child_id = _compile_node(inp_val["block"], blocks_store, block_id, top_level=False)
                    compiled_inputs[inp_name] = [2, child_id]
                elif t in ("reporter_block", "block"):
                    child_id = _compile_node(inp_val["block"], blocks_store, block_id, top_level=False)
                    compiled_inputs[inp_name] = [3, child_id, [10, ""]]
                else:
                    compiled_inputs[inp_name] = [1, [10, str(inp_val.get("value", ""))]]

    if "substack" in node and node["substack"]:
        sub_first = _compile_stack(node["substack"], blocks_store, parent_id=block_id, top_level=False)
        if sub_first:
            compiled_inputs["SUBSTACK"] = [2, sub_first]

    if "substack2" in node and node["substack2"]:
        sub2_first = _compile_stack(node["substack2"], blocks_store, parent_id=block_id, top_level=False)
        if sub2_first:
            compiled_inputs["SUBSTACK2"] = [2, sub2_first]

    block_obj: dict[str, Any] = {
        "opcode": node["opcode"],
        "next": None,
        "parent": parent_id,
        "inputs": compiled_inputs,
        "fields": compiled_fields,
        "shadow": is_shadow,
        "topLevel": top_level
    }

    if "mutation" in node:
        block_obj["mutation"] = node["mutation"]

    if top_level:
        block_obj["x"] = x
        block_obj["y"] = y

    blocks_store[block_id] = block_obj
    return block_id


def _compile_stack(nodes: list[dict], blocks_store: dict, parent_id: str | None = None, top_level: bool = False, x: int = 50, y: int = 50) -> str | None:
    first_id = None
    prev_id = parent_id
    for idx, node in enumerate(nodes):
        is_top = top_level and idx == 0
        curr_id = _compile_node(node, blocks_store, parent_id=prev_id, top_level=is_top, x=x, y=y)
        if idx == 0:
            first_id = curr_id
        else:
            blocks_store[prev_id]["next"] = curr_id
        prev_id = curr_id
    return first_id


class _LiveBridgeHandler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/status"):
            payload = json.dumps({
                "filepath": LAST_SAVED_SB3,
                "filename": os.path.basename(LAST_SAVED_SB3) if LAST_SAVED_SB3 else "",
                "timestamp": LAST_SAVED_TS
            }).encode("utf-8")
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(payload)
        elif self.path.startswith("/latest.sb3"):
            if not LAST_SAVED_SB3 or not os.path.exists(LAST_SAVED_SB3):
                self.send_response(404)
                self._cors()
                self.end_headers()
                return
            with open(LAST_SAVED_SB3, "rb") as f:
                data = f.read()
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/x.scratch.sb3")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(404)
            self._cors()
            self.end_headers()

    def log_message(self, format, *args):
        return


# ==========================================
# 1. PROJECT, EXTENSIONS, BRIDGE & TURBOWARP
# ==========================================

@mcp.tool()
def start_live_reload_bridge(port: int = 8765) -> str:
    """Starts a local HTTP server (http://127.0.0.1:8765) so TurboWarp's bridge_userscript.js can auto-reload .sb3 updates live."""
    global BRIDGE_SERVER_STARTED
    if BRIDGE_SERVER_STARTED:
        return f"Live reload bridge already running on http://127.0.0.1:{port}"
    server = ThreadingHTTPServer(("127.0.0.1", port), _LiveBridgeHandler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    BRIDGE_SERVER_STARTED = True
    return f"Started TurboWarp Live Reload Bridge on http://127.0.0.1:{port}"


@mcp.tool()
def set_default_directory(directory_path: str) -> str:
    """Sets a default folder (e.g., Desktop) so relative .sb3 filenames resolve there automatically."""
    global DEFAULT_OUTPUT_DIR
    os.makedirs(directory_path, exist_ok=True)
    DEFAULT_OUTPUT_DIR = directory_path
    return f"Default output directory set to: {DEFAULT_OUTPUT_DIR}"


@mcp.tool()
def create_scratch_project(filepath: str) -> str:
    """Creates a new empty Scratch 3.0 (.sb3) project file at the given filepath."""
    resolved = _resolve_path(filepath)
    backdrop_svg = b'<svg version="1.1" width="480" height="360" viewBox="0 0 480 360" xmlns="http://www.w3.org/2000/svg"><rect width="480" height="360" fill="#FFFFFF"/></svg>'
    backdrop_md5 = _md5(backdrop_svg)
    backdrop_filename = f"{backdrop_md5}.svg"

    project_json = {
        "targets": [
            {
                "isStage": True,
                "name": "Stage",
                "variables": {},
                "lists": {},
                "broadcasts": {},
                "blocks": {},
                "comments": {},
                "currentCostume": 0,
                "costumes": [
                    {
                        "name": "backdrop1",
                        "dataFormat": "svg",
                        "assetId": backdrop_md5,
                        "md5ext": backdrop_filename,
                        "rotationCenterX": 240,
                        "rotationCenterY": 180
                    }
                ],
                "sounds": [],
                "volume": 100,
                "layerOrder": 0,
                "tempo": 60,
                "videoTransparency": 50,
                "videoState": "on",
                "textToSpeechLanguage": None
            }
        ],
        "monitors": [],
        "extensions": [],
        "meta": {
            "semver": "3.0.0",
            "vm": "0.2.0",
            "agent": "Scratch-mcp-cli"
        }
    }

    _save_sb3(resolved, project_json, {backdrop_filename: backdrop_svg}, backup=False)
    return f"Created new Scratch project at {resolved}"


@mcp.tool()
def list_scratch_extensions() -> str:
    """Lists all official Scratch 3.0 extension IDs and example opcodes supported by add_extension."""
    lines = [f"- {k}: {v}" for k, v in OFFICIAL_EXTENSIONS.items()]
    lines.append("- Custom TurboWarp extensions: pass any extension_id along with its extension_url.")
    return "\n".join(lines)


@mcp.tool()
def add_extension(filepath: str, extension_id: str, extension_url: str = "") -> str:
    """Enables an official Scratch 3.0 extension or a custom TurboWarp extension URL inside the .sb3 project."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    if extension_id not in project_data.setdefault("extensions", []):
        project_data["extensions"].append(extension_id)

    if extension_url:
        project_data.setdefault("extensionURLs", {})[extension_id] = extension_url

    _save_sb3(resolved, project_data, assets)
    return f"Enabled extension '{extension_id}' in {resolved}."


@mcp.tool()
def configure_turbowarp(
    filepath: str,
    framerate: int = 60,
    interpolation: bool = False,
    remove_clones_limit: bool = True,
    disable_fencing: bool = True,
    width: int = 480,
    height: int = 360
) -> str:
    """Injects a TurboWarp configuration comment on the Stage (60 FPS, unlimited clones, no fencing, custom stage size)."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    stage = _get_target(project_data, "Stage")
    tw_config = {
        "framerate": framerate,
        "runtimeOptions": {
            "maxClones": 1000000000 if remove_clones_limit else 300,
            "miscLimits": not disable_fencing,
            "fencing": not disable_fencing
        },
        "interpolation": interpolation,
        "width": width,
        "height": height
    }
    comment_text = f"Configuration for https://turbowarp.org/\nYou can move, resize, and minimize this comment, but don't edit it by hand. This comment can be deleted to remove the stored settings.\n{json.dumps(tw_config)} // _twconfig_"

    existing_id = next((cid for cid, c in stage["comments"].items() if "_twconfig_" in c.get("text", "")), None)
    cid = existing_id or _uid()
    stage["comments"][cid] = {
        "blockId": None,
        "x": 20,
        "y": 20,
        "width": 350,
        "height": 170,
        "minimized": True,
        "text": comment_text
    }

    _save_sb3(resolved, project_data, assets)
    return f"Applied TurboWarp settings ({framerate} FPS, {width}x{height}) to {resolved}."


# ==========================================
# 2. SPRITES, ART GENERATORS & ASSETS
# ==========================================

@mcp.tool()
def create_sprite(filepath: str, sprite_name: str, shape: str = "circle", color: str = "#FF4C4C", x: int = 0, y: int = 0) -> str:
    """Adds a new sprite with a basic vector costume (circle, square, or triangle)."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    svg_bytes = _create_default_svg(color=color, shape=shape)
    svg_md5 = _md5(svg_bytes)
    svg_filename = f"{svg_md5}.svg"
    assets[svg_filename] = svg_bytes

    new_sprite = {
        "isStage": False,
        "name": sprite_name,
        "variables": {},
        "lists": {},
        "broadcasts": {},
        "blocks": {},
        "comments": {},
        "currentCostume": 0,
        "costumes": [
            {
                "name": "costume1",
                "bitmapResolution": 1,
                "dataFormat": "svg",
                "assetId": svg_md5,
                "md5ext": svg_filename,
                "rotationCenterX": 50,
                "rotationCenterY": 50
            }
        ],
        "sounds": [],
        "volume": 100,
        "layerOrder": len(project_data["targets"]),
        "visible": True,
        "x": x,
        "y": y,
        "size": 100,
        "direction": 90,
        "draggable": False,
        "rotationStyle": "all around"
    }

    project_data["targets"].append(new_sprite)
    _save_sb3(resolved, project_data, assets)
    return f"Sprite '{sprite_name}' added to {resolved}"


@mcp.tool()
def duplicate_sprite(filepath: str, source_sprite: str, new_sprite_name: str, x: int = 20, y: int = 20) -> str:
    """Clones an existing sprite (including all costumes, sounds, local variables, and blocks) under a new name."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    src = _get_target(project_data, source_sprite)
    if not src or src.get("isStage"):
        return f"Error: Sprite '{source_sprite}' not found."
    if _get_target(project_data, new_sprite_name):
        return f"Error: Sprite '{new_sprite_name}' already exists."

    cloned = copy.deepcopy(src)
    cloned["name"] = new_sprite_name
    cloned["x"] = x
    cloned["y"] = y
    cloned["layerOrder"] = len(project_data["targets"])

    project_data["targets"].append(cloned)
    _save_sb3(resolved, project_data, assets)
    return f"Duplicated '{source_sprite}' as '{new_sprite_name}'."


@mcp.tool()
def reorder_sprite_layer(filepath: str, sprite_name: str, layer_action: str = "front", exact_layer: int = 1) -> str:
    """Changes a sprite's drawing order ('front', 'back', or 'exact' using exact_layer)."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    sprites = [t for t in project_data["targets"] if not t["isStage"]]
    target = next((s for s in sprites if s["name"] == sprite_name), None)
    if not target:
        return f"Error: Sprite '{sprite_name}' not found."

    sprites.remove(target)
    if layer_action == "back":
        sprites.insert(0, target)
    elif layer_action == "exact":
        idx = max(0, min(len(sprites), exact_layer - 1))
        sprites.insert(idx, target)
    else:
        sprites.append(target)

    for idx, sp in enumerate(sprites, start=1):
        sp["layerOrder"] = idx

    _save_sb3(resolved, project_data, assets)
    return f"Updated layer order for '{sprite_name}' ({layer_action})."


@mcp.tool()
def add_custom_svg_sprite(
    filepath: str,
    sprite_name: str,
    svg_code: str,
    costume_name: str = "",
    x: int = 0,
    y: int = 0,
    rotation_center_x: int = 50,
    rotation_center_y: int = 50
) -> str:
    """Adds a sprite (or appends a new costume if the sprite already exists) using custom SVG XML artwork."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    svg_bytes = svg_code.encode("utf-8")
    svg_md5 = _md5(svg_bytes)
    svg_filename = f"{svg_md5}.svg"
    assets[svg_filename] = svg_bytes

    existing = _get_target(project_data, sprite_name)
    if existing:
        c_name = costume_name or f"costume{len(existing['costumes']) + 1}"
        existing["costumes"].append({
            "name": c_name,
            "bitmapResolution": 1,
            "dataFormat": "svg",
            "assetId": svg_md5,
            "md5ext": svg_filename,
            "rotationCenterX": rotation_center_x,
            "rotationCenterY": rotation_center_y
        })
        _save_sb3(resolved, project_data, assets)
        return f"Added costume '{c_name}' to existing sprite '{sprite_name}'."

    new_sprite = {
        "isStage": False,
        "name": sprite_name,
        "variables": {},
        "lists": {},
        "broadcasts": {},
        "blocks": {},
        "comments": {},
        "currentCostume": 0,
        "costumes": [
            {
                "name": costume_name or "costume1",
                "bitmapResolution": 1,
                "dataFormat": "svg",
                "assetId": svg_md5,
                "md5ext": svg_filename,
                "rotationCenterX": rotation_center_x,
                "rotationCenterY": rotation_center_y
            }
        ],
        "sounds": [],
        "volume": 100,
        "layerOrder": len(project_data["targets"]),
        "visible": True,
        "x": x,
        "y": y,
        "size": 100,
        "direction": 90,
        "draggable": False,
        "rotationStyle": "all around"
    }

    project_data["targets"].append(new_sprite)
    _save_sb3(resolved, project_data, assets)
    return f"Custom SVG sprite '{sprite_name}' added to {resolved}"


@mcp.tool()
def edit_costume_svg(filepath: str, target_name: str, costume_name: str, new_svg_code: str) -> str:
    """Replaces the SVG artwork of an existing costume or backdrop without removing it."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    costume = next((c for c in target["costumes"] if c["name"] == costume_name), None)
    if not costume:
        return f"Error: Costume '{costume_name}' not found on '{target_name}'."

    svg_bytes = new_svg_code.encode("utf-8")
    svg_md5 = _md5(svg_bytes)
    svg_filename = f"{svg_md5}.svg"
    assets[svg_filename] = svg_bytes

    costume["dataFormat"] = "svg"
    costume["assetId"] = svg_md5
    costume["md5ext"] = svg_filename

    _save_sb3(resolved, project_data, assets)
    return f"Updated SVG artwork for '{costume_name}' on '{target_name}'."


@mcp.tool()
def add_pixel_art_sprite(
    filepath: str,
    sprite_name: str,
    rows: list[str],
    palette: dict[str, str],
    pixel_size: int = 4,
    costume_name: str = "",
    x: int = 0,
    y: int = 0
) -> str:
    """Creates a crisp pixel-art sprite (or adds an animation costume if the sprite exists) from ASCII rows and a color palette."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."
    if not rows:
        return "Error: rows cannot be empty."

    height_px = len(rows)
    width_px = max(len(r) for r in rows)
    total_w = width_px * pixel_size
    total_h = height_px * pixel_size

    rects = []
    for r_idx, row in enumerate(rows):
        for c_idx, ch in enumerate(row):
            if ch in palette and ch not in (".", " "):
                color = palette[ch]
                rects.append(
                    f'<rect x="{c_idx * pixel_size}" y="{r_idx * pixel_size}" width="{pixel_size}" height="{pixel_size}" fill="{color}"/>'
                )

    svg_code = (
        f'<svg version="1.1" width="{total_w}" height="{total_h}" viewBox="0 0 {total_w} {total_h}" '
        f'shape-rendering="crispEdges" xmlns="http://www.w3.org/2000/svg">{"".join(rects)}</svg>'
    )
    return add_custom_svg_sprite(
        filepath=resolved,
        sprite_name=sprite_name,
        svg_code=svg_code,
        costume_name=costume_name,
        x=x,
        y=y,
        rotation_center_x=total_w // 2,
        rotation_center_y=total_h // 2
    )


@mcp.tool()
def generate_ui_button(
    filepath: str,
    sprite_name: str,
    label: str,
    bg_color: str = "#4C97FF",
    hover_color: str = "#3373CC",
    text_color: str = "#FFFFFF",
    width: int = 160,
    height: int = 48,
    x: int = 0,
    y: int = 0
) -> str:
    """Creates a UI button sprite with 2 costumes ('normal' and 'hover') and centered vector text."""
    def _btn_svg(fill: str) -> str:
        return (
            f'<svg version="1.1" width="{width}" height="{height}" viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg">'
            f'<rect x="2" y="2" width="{width - 4}" height="{height - 4}" rx="12" fill="{fill}" stroke="#1E1E2E" stroke-width="3"/>'
            f'<text x="{width / 2}" y="{height / 2 + 6}" font-family="sans-serif" font-weight="bold" font-size="18" '
            f'fill="{text_color}" text-anchor="middle">{label}</text></svg>'
        )

    res1 = add_custom_svg_sprite(filepath, sprite_name, _btn_svg(bg_color), costume_name="normal", x=x, y=y, rotation_center_x=width // 2, rotation_center_y=height // 2)
    if res1.startswith("Error"):
        return res1
    add_custom_svg_sprite(filepath, sprite_name, _btn_svg(hover_color), costume_name="hover", x=x, y=y, rotation_center_x=width // 2, rotation_center_y=height // 2)
    return f"Created UI button sprite '{sprite_name}' with 'normal' and 'hover' costumes."


@mcp.tool()
def generate_health_bar(
    filepath: str,
    sprite_name: str = "HealthBar",
    steps: int = 10,
    fill_color: str = "#2ECC71",
    bg_color: str = "#2C3E50",
    width: int = 140,
    height: int = 22,
    x: int = -140,
    y: int = 150
) -> str:
    """Creates a progress/health bar sprite with (steps + 1) costumes from 0% ('hp_0') to 100% ('hp_10')."""
    steps = max(2, min(50, steps))
    for i in range(steps + 1):
        inner_w = int(((width - 6) * i) / steps)
        fill_rect = f'<rect x="3" y="3" width="{inner_w}" height="{height - 6}" rx="4" fill="{fill_color}"/>' if inner_w > 0 else ""
        svg = (
            f'<svg version="1.1" width="{width}" height="{height}" viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg">'
            f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="6" fill="{bg_color}" stroke="#000" stroke-width="2"/>'
            f'{fill_rect}</svg>'
        )
        res = add_custom_svg_sprite(
            filepath, sprite_name, svg, costume_name=f"hp_{i}", x=x, y=y,
            rotation_center_x=width // 2, rotation_center_y=height // 2
        )
        if res.startswith("Error"):
            return res
    return f"Created health bar '{sprite_name}' with {steps + 1} costumes (hp_0 to hp_{steps})."


@mcp.tool()
def create_text_engine(
    filepath: str,
    sprite_name: str = "TextEngine",
    text_color: str = "#FFFFFF",
    font_size: int = 22,
    letter_spacing: int = 14
) -> str:
    """
    Enables the 'pen' extension, generates 37 vector costumes (A-Z, 0-9, space) on a TextEngine sprite,
    and creates a warp custom block 'draw_text (text) at x (x) y (y)' using pen_stamp.
    """
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    add_extension(resolved, "pen")
    chars = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
    for ch in chars:
        svg = (
            f'<svg version="1.1" width="32" height="32" viewBox="0 0 32 32" xmlns="http://www.w3.org/2000/svg">'
            f'<text x="16" y="24" font-family="monospace" font-weight="bold" font-size="{font_size}" '
            f'fill="{text_color}" stroke="#000000" stroke-width="1" text-anchor="middle">{ch}</text></svg>'
        )
        add_custom_svg_sprite(resolved, sprite_name, svg, costume_name=ch, x=0, y=0, rotation_center_x=16, rotation_center_y=16)

    space_svg = '<svg version="1.1" width="32" height="32" viewBox="0 0 32 32" xmlns="http://www.w3.org/2000/svg"></svg>'
    add_custom_svg_sprite(resolved, sprite_name, space_svg, costume_name=" ", x=0, y=0, rotation_center_x=16, rotation_center_y=16)
    configure_sprite(resolved, sprite_name, visible=False)

    idx_var = json.loads(add_variable(resolved, "_txt_idx", 1, target_name=sprite_name))
    idx_id = idx_var["variable_id"]
    idx_rep = {"type": "variable", "name": "_txt_idx", "id": idx_id}

    def _arg(name: str) -> dict:
        return {"type": "reporter_block", "block": {"opcode": "argument_reporter_string_number", "fields": {"VALUE": [name, None]}}}

    body = [
        {"opcode": "motion_gotoxy", "inputs": {"X": _arg("x"), "Y": _arg("y")}},
        {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["_txt_idx", idx_id]}, "inputs": {"VALUE": 1}},
        {
            "opcode": "control_repeat",
            "inputs": {"TIMES": {"type": "reporter_block", "block": {"opcode": "operator_length", "inputs": {"STRING": _arg("text")}}}},
            "substack": [
                {
                    "opcode": "looks_switchcostumeto",
                    "inputs": {
                        "COSTUME": {
                            "type": "reporter_block",
                            "block": {"opcode": "operator_letter_of", "inputs": {"LETTER": idx_rep, "STRING": _arg("text")}}
                        }
                    }
                },
                {"opcode": "pen_stamp"},
                {"opcode": "motion_changexby", "inputs": {"DX": letter_spacing}},
                {"opcode": "data_changevariableby", "fields": {"VARIABLE": ["_txt_idx", idx_id]}, "inputs": {"VALUE": 1}}
            ]
        }
    ]
    res = create_custom_block(
        resolved,
        sprite_name,
        "draw_text",
        params=[{"name": "text", "type": "number_or_text"}, {"name": "x", "type": "number_or_text"}, {"name": "y", "type": "number_or_text"}],
        warp=True,
        body_blocks=body
    )
    return f"Created pen-stamp TextEngine sprite with A-Z/0-9 costumes and warp custom block: {res}"


@mcp.tool()
def add_backdrop(filepath: str, backdrop_name: str, svg_code: str) -> str:
    """Adds a custom SVG backdrop to the Stage."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    stage = _get_target(project_data, "Stage")
    svg_bytes = svg_code.encode("utf-8")
    svg_md5 = _md5(svg_bytes)
    svg_filename = f"{svg_md5}.svg"
    assets[svg_filename] = svg_bytes

    stage["costumes"].append({
        "name": backdrop_name,
        "dataFormat": "svg",
        "assetId": svg_md5,
        "md5ext": svg_filename,
        "rotationCenterX": 240,
        "rotationCenterY": 180
    })

    _save_sb3(resolved, project_data, assets)
    return f"Added backdrop '{backdrop_name}' to Stage."


@mcp.tool()
def add_gradient_backdrop(
    filepath: str,
    backdrop_name: str,
    top_color: str = "#1A2980",
    bottom_color: str = "#26D0CE",
    direction: str = "vertical"
) -> str:
    """Creates a smooth gradient backdrop on the Stage ('vertical', 'horizontal', or 'radial')."""
    if direction == "horizontal":
        grad = f'<linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="0%"><stop offset="0%" stop-color="{top_color}"/><stop offset="100%" stop-color="{bottom_color}"/></linearGradient>'
    elif direction == "radial":
        grad = f'<radialGradient id="g" cx="50%" cy="50%" r="70%"><stop offset="0%" stop-color="{top_color}"/><stop offset="100%" stop-color="{bottom_color}"/></radialGradient>'
    else:
        grad = f'<linearGradient id="g" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="{top_color}"/><stop offset="100%" stop-color="{bottom_color}"/></linearGradient>'

    svg = (
        f'<svg version="1.1" width="480" height="360" viewBox="0 0 480 360" xmlns="http://www.w3.org/2000/svg">'
        f'<defs>{grad}</defs><rect width="480" height="360" fill="url(#g)"/></svg>'
    )
    return add_backdrop(filepath, backdrop_name, svg)


@mcp.tool()
def generate_tilemap_backdrop(
    filepath: str,
    backdrop_name: str,
    rows: list[str],
    palette: dict[str, str],
    bg_color: str = "#87CEEB"
) -> str:
    """Generates a level tilemap backdrop (480x360) from a grid of ASCII rows and a color dictionary."""
    if not rows:
        return "Error: rows cannot be empty."
    num_r = len(rows)
    num_c = max(len(r) for r in rows)
    tile_w = 480.0 / num_c
    tile_h = 360.0 / num_r

    rects = [f'<rect width="480" height="360" fill="{bg_color}"/>']
    for r_idx, row in enumerate(rows):
        for c_idx, ch in enumerate(row):
            if ch in palette and ch not in (".", " "):
                rects.append(
                    f'<rect x="{c_idx * tile_w:.2f}" y="{r_idx * tile_h:.2f}" width="{tile_w + 0.5:.2f}" height="{tile_h + 0.5:.2f}" fill="{palette[ch]}"/>'
                )

    svg = (
        f'<svg version="1.1" width="480" height="360" viewBox="0 0 480 360" '
        f'shape-rendering="crispEdges" xmlns="http://www.w3.org/2000/svg">{"".join(rects)}</svg>'
    )
    return add_backdrop(filepath, backdrop_name, svg)


@mcp.tool()
def import_asset(
    filepath: str,
    target_name: str,
    local_asset_path: str,
    asset_name: str = "",
    rotation_center_x: int = 50,
    rotation_center_y: int = 50
) -> str:
    """Imports a local .svg, .png, .jpg, .wav, or .mp3 file from disk into a sprite or Stage as a costume or sound."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: Project {resolved} not found."
    if not os.path.exists(local_asset_path):
        return f"Error: Asset file {local_asset_path} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    ext = os.path.splitext(local_asset_path)[1].lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    if ext not in ("svg", "png", "jpg", "wav", "mp3"):
        return f"Error: Unsupported file extension '.{ext}'."

    with open(local_asset_path, "rb") as f:
        raw_bytes = f.read()

    asset_md5 = _md5(raw_bytes)
    md5_filename = f"{asset_md5}.{ext}"
    assets[md5_filename] = raw_bytes
    clean_name = asset_name or os.path.splitext(os.path.basename(local_asset_path))[0]

    if ext in ("svg", "png", "jpg"):
        entry = {
            "name": clean_name,
            "dataFormat": ext,
            "assetId": asset_md5,
            "md5ext": md5_filename,
            "rotationCenterX": rotation_center_x,
            "rotationCenterY": rotation_center_y
        }
        if ext in ("png", "jpg"):
            entry["bitmapResolution"] = 2
        target["costumes"].append(entry)
        kind = "costume"
    else:
        target["sounds"].append({
            "name": clean_name,
            "dataFormat": ext,
            "assetId": asset_md5,
            "md5ext": md5_filename,
            "rate": 44100,
            "sampleCount": len(raw_bytes) // 2
        })
        kind = "sound"

    _save_sb3(resolved, project_data, assets)
    return f"Imported {kind} '{clean_name}' ({md5_filename}) into '{target_name}'."


@mcp.tool()
def add_synth_sound(
    filepath: str,
    target_name: str,
    sound_name: str,
    preset: str = "jump",
    frequency: float = 440.0,
    duration: float = 0.3
) -> str:
    """Synthesizes a retro 8-bit WAV sound effect ('jump', 'coin', 'laser', 'explosion', 'hit', 'powerup', 'blip', 'tone')."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    wav_bytes, sample_count = _generate_wav_bytes(preset=preset, frequency=frequency, duration=duration)
    wav_md5 = _md5(wav_bytes)
    wav_filename = f"{wav_md5}.wav"
    assets[wav_filename] = wav_bytes

    target["sounds"].append({
        "name": sound_name,
        "dataFormat": "wav",
        "assetId": wav_md5,
        "md5ext": wav_filename,
        "rate": 22050,
        "sampleCount": sample_count
    })

    _save_sb3(resolved, project_data, assets)
    return f"Added synthesized '{preset}' sound '{sound_name}' to '{target_name}'."


@mcp.tool()
def add_chiptune_melody(
    filepath: str,
    target_name: str,
    sound_name: str,
    notes: list[str],
    tempo_bpm: int = 140
) -> str:
    """Synthesizes a multi-note 8-bit chiptune melody WAV and attaches it to a sprite or Stage."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."
    if not notes:
        return "Error: notes list cannot be empty."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    sample_rate = 22050
    note_dur = 60.0 / max(40, tempo_bpm) / 2.0
    samples_per_note = max(1, int(sample_rate * note_dur))
    frames = bytearray()

    for note in notes:
        freq = NOTE_FREQS.get(note.upper().strip(), 0.0)
        for i in range(samples_per_note):
            if freq <= 0:
                sample = 0
            else:
                t = i / sample_rate
                env = max(0.0, 1.0 - (i / samples_per_note) * 0.4)
                wave_val = 1.0 if math.sin(2 * math.pi * freq * t) >= 0 else -1.0
                sample = int(wave_val * env * 0.55 * 32767)
            frames.extend(struct.pack("<h", sample))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))

    wav_bytes = buf.getvalue()
    wav_md5 = _md5(wav_bytes)
    wav_filename = f"{wav_md5}.wav"
    assets[wav_filename] = wav_bytes

    target["sounds"].append({
        "name": sound_name,
        "dataFormat": "wav",
        "assetId": wav_md5,
        "md5ext": wav_filename,
        "rate": sample_rate,
        "sampleCount": len(frames) // 2
    })

    _save_sb3(resolved, project_data, assets)
    return f"Added chiptune melody '{sound_name}' ({len(notes)} notes) to '{target_name}'."


@mcp.tool()
def configure_sprite(
    filepath: str,
    sprite_name: str,
    x: int | None = None,
    y: int | None = None,
    size: int | None = None,
    direction: int | None = None,
    visible: bool | None = None,
    draggable: bool | None = None,
    rotation_style: str | None = None,
    layer_order: int | None = None
) -> str:
    """Updates a sprite's properties (position, size, direction, visibility, draggable, rotation_style)."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, sprite_name)
    if not target or target.get("isStage"):
        return f"Error: Sprite '{sprite_name}' not found."

    if x is not None:
        target["x"] = x
    if y is not None:
        target["y"] = y
    if size is not None:
        target["size"] = size
    if direction is not None:
        target["direction"] = direction
    if visible is not None:
        target["visible"] = visible
    if draggable is not None:
        target["draggable"] = draggable
    if rotation_style is not None:
        target["rotationStyle"] = rotation_style
    if layer_order is not None:
        target["layerOrder"] = layer_order

    _save_sb3(resolved, project_data, assets)
    return f"Updated properties for sprite '{sprite_name}'."


# ==========================================
# 3. VARIABLES, LISTS, BROADCASTS & MONITORS
# ==========================================

@mcp.tool()
def add_variable(filepath: str, variable_name: str, initial_value: Any = 0, target_name: str = "Stage") -> str:
    """Creates a global (Stage) or local (sprite) variable and returns its internal Scratch ID."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    var_id = f"var_{_uid()[:10]}"
    target["variables"][var_id] = [variable_name, initial_value]
    _save_sb3(resolved, project_data, assets)
    return json.dumps({"variable_name": variable_name, "variable_id": var_id, "target": target_name})


@mcp.tool()
def toggle_monitor(
    filepath: str,
    variable_id: str,
    variable_name: str,
    visible: bool = True,
    mode: str = "default",
    x: int = 5,
    y: int = 5,
    slider_min: float = 0,
    slider_max: float = 100
) -> str:
    """Shows, hides, positions, or styles a variable monitor on the Stage (mode: 'default', 'large', or 'slider')."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    monitors = project_data.setdefault("monitors", [])
    existing = next((m for m in monitors if m.get("id") == variable_id), None)

    monitor_obj = {
        "id": variable_id,
        "mode": mode,
        "opcode": "data_variable",
        "params": {"VARIABLE": variable_name},
        "spriteName": None,
        "value": 0,
        "width": 0,
        "height": 0,
        "x": x,
        "y": y,
        "visible": visible,
        "sliderMin": slider_min,
        "sliderMax": slider_max,
        "isDiscrete": True
    }

    if existing:
        existing.update(monitor_obj)
    else:
        monitors.append(monitor_obj)

    _save_sb3(resolved, project_data, assets)
    return f"Configured monitor for '{variable_name}' (visible={visible}, mode={mode})."


@mcp.tool()
def add_list(filepath: str, list_name: str, initial_items: list[Any] | None = None, target_name: str = "Stage") -> str:
    """Creates a global (Stage) or local (sprite) list and returns its internal Scratch ID."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    list_id = f"list_{_uid()[:10]}"
    target["lists"][list_id] = [list_name, initial_items or []]
    _save_sb3(resolved, project_data, assets)
    return json.dumps({"list_name": list_name, "list_id": list_id, "target": target_name})


@mcp.tool()
def add_broadcast(filepath: str, message_name: str) -> str:
    """Registers a broadcast message on the Stage and returns its internal Scratch ID."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    stage = _get_target(project_data, "Stage")
    bcast_id = f"bcast_{_uid()[:10]}"
    stage["broadcasts"][bcast_id] = message_name
    _save_sb3(resolved, project_data, assets)
    return json.dumps({"message_name": message_name, "broadcast_id": bcast_id})


# ==========================================
# 4. SCRIPTS, GAMEPLAY PRESETS, RPG & MULTIPLAYER
# ==========================================

@mcp.tool()
def create_custom_block(
    filepath: str,
    target_name: str,
    block_name: str,
    params: list[dict] | None = None,
    warp: bool = False,
    body_blocks: list[dict] | None = None,
    x: int = 300,
    y: int = 50
) -> str:
    """Creates a 'My Blocks' custom procedure definition with optional arguments and 'Run without screen refresh' (warp)."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    params = params or []
    arg_ids, arg_names, arg_defaults, proccode_parts = [], [], [], [block_name]
    proto_inputs = {}
    def_id = _uid()
    proto_id = _uid()

    for p in params:
        aid = f"arg_{_uid()[:8]}"
        p_name = p["name"]
        p_type = p.get("type", "number_or_text")
        arg_ids.append(aid)
        arg_names.append(p_name)

        if p_type == "boolean":
            proccode_parts.append("%b")
            arg_defaults.append("false")
            rep_opcode = "argument_reporter_boolean"
        else:
            proccode_parts.append("%s")
            arg_defaults.append("")
            rep_opcode = "argument_reporter_string_number"

        rep_id = _uid()
        target["blocks"][rep_id] = {
            "opcode": rep_opcode,
            "next": None,
            "parent": proto_id,
            "inputs": {},
            "fields": {"VALUE": [p_name, None]},
            "shadow": True,
            "topLevel": False
        }
        proto_inputs[aid] = [1, rep_id]

    proccode = " ".join(proccode_parts)
    mutation = {
        "tagName": "mutation",
        "children": [],
        "proccode": proccode,
        "argumentids": json.dumps(arg_ids),
        "argumentnames": json.dumps(arg_names),
        "argumentdefaults": json.dumps(arg_defaults),
        "warp": "true" if warp else "false"
    }

    target["blocks"][proto_id] = {
        "opcode": "procedures_prototype",
        "next": None,
        "parent": def_id,
        "inputs": proto_inputs,
        "fields": {},
        "shadow": True,
        "topLevel": False,
        "mutation": mutation
    }

    target["blocks"][def_id] = {
        "opcode": "procedures_definition",
        "next": None,
        "parent": None,
        "inputs": {"custom_block": [1, proto_id]},
        "fields": {},
        "shadow": False,
        "topLevel": True,
        "x": x,
        "y": y
    }

    if body_blocks:
        first_body = _compile_stack(body_blocks, target["blocks"], parent_id=def_id, top_level=False)
        target["blocks"][def_id]["next"] = first_body

    _save_sb3(resolved, project_data, assets)
    return json.dumps({
        "definition_id": def_id,
        "proccode": proccode,
        "argumentids": arg_ids,
        "warp": warp
    })


@mcp.tool()
def add_script(filepath: str, target_name: str, blocks_tree: list[dict], x: int = 50, y: int = 50) -> str:
    """Universal Scratch 3.0 script builder supporting EVERY core and extension block opcode."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    first_id = _compile_stack(blocks_tree, target["blocks"], parent_id=None, top_level=True, x=x, y=y)
    _save_sb3(resolved, project_data, assets)
    return f"Compiled script starting at block '{first_id}' on '{target_name}'."


@mcp.tool()
def create_keyboard_movement(
    filepath: str,
    sprite_name: str,
    mode: str = "4way",
    speed: int = 5,
    jump_force: int = 14,
    gravity: float = -0.8,
    ground_color: str = "#2ECC71"
) -> str:
    """Generates a ready-to-play keyboard movement script ('4way', 'tank', or 'platformer')."""
    def _key_or(key1: str, key2: str) -> dict:
        return {
            "type": "boolean_block",
            "block": {
                "opcode": "operator_or",
                "inputs": {
                    "OPERAND1": {"type": "boolean_block", "block": {"opcode": "sensing_keypressed", "inputs": {"KEY_OPTION": {"type": "shadow_menu", "opcode": "sensing_keyoptions", "fields": {"KEY_OPTION": [key1, None]}}}}},
                    "OPERAND2": {"type": "boolean_block", "block": {"opcode": "sensing_keypressed", "inputs": {"KEY_OPTION": {"type": "shadow_menu", "opcode": "sensing_keyoptions", "fields": {"KEY_OPTION": [key2, None]}}}}}
                }
            }
        }

    if mode == "tank":
        loop_body = [
            {"opcode": "control_if", "inputs": {"CONDITION": _key_or("up arrow", "w")}, "substack": [{"opcode": "motion_movesteps", "inputs": {"STEPS": speed}}]},
            {"opcode": "control_if", "inputs": {"CONDITION": _key_or("down arrow", "s")}, "substack": [{"opcode": "motion_movesteps", "inputs": {"STEPS": -speed}}]},
            {"opcode": "control_if", "inputs": {"CONDITION": _key_or("left arrow", "a")}, "substack": [{"opcode": "motion_turnleft", "inputs": {"DEGREES": speed}}]},
            {"opcode": "control_if", "inputs": {"CONDITION": _key_or("right arrow", "d")}, "substack": [{"opcode": "motion_turnright", "inputs": {"DEGREES": speed}}]},
        ]
        tree = [{"opcode": "event_whenflagclicked"}, {"opcode": "control_forever", "substack": loop_body}]
        return add_script(filepath, sprite_name, tree)

    if mode == "platformer":
        vy_info = json.loads(add_variable(filepath, f"{sprite_name}_vy", 0, target_name=sprite_name))
        if "Error" in vy_info:
            return str(vy_info)
        vy_id = vy_info["variable_id"]
        vy_name = vy_info["variable_name"]
        vy_rep = {"type": "variable", "name": vy_name, "id": vy_id}

        loop_body = [
            {"opcode": "control_if", "inputs": {"CONDITION": _key_or("left arrow", "a")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": -speed}}, {"opcode": "motion_pointindirection", "inputs": {"DIRECTION": -90}}]},
            {"opcode": "control_if", "inputs": {"CONDITION": _key_or("right arrow", "d")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": speed}}, {"opcode": "motion_pointindirection", "inputs": {"DIRECTION": 90}}]},
            {"opcode": "data_changevariableby", "fields": {"VARIABLE": [vy_name, vy_id]}, "inputs": {"VALUE": gravity}},
            {"opcode": "motion_changeyby", "inputs": {"DY": vy_rep}},
            {
                "opcode": "control_if",
                "inputs": {"CONDITION": {"type": "boolean_block", "block": {"opcode": "sensing_touchingcolor", "inputs": {"COLOR": ground_color}}}},
                "substack": [
                    {"opcode": "data_setvariableto", "fields": {"VARIABLE": [vy_name, vy_id]}, "inputs": {"VALUE": 0}},
                    {"opcode": "control_if", "inputs": {"CONDITION": _key_or("up arrow", "w")}, "substack": [{"opcode": "data_setvariableto", "fields": {"VARIABLE": [vy_name, vy_id]}, "inputs": {"VALUE": jump_force}}]}
                ]
            }
        ]
        tree = [
            {"opcode": "event_whenflagclicked"},
            {"opcode": "data_setvariableto", "fields": {"VARIABLE": [vy_name, vy_id]}, "inputs": {"VALUE": 0}},
            {"opcode": "control_forever", "substack": loop_body}
        ]
        return add_script(filepath, sprite_name, tree)

    loop_body = [
        {"opcode": "control_if", "inputs": {"CONDITION": _key_or("up arrow", "w")}, "substack": [{"opcode": "motion_changeyby", "inputs": {"DY": speed}}]},
        {"opcode": "control_if", "inputs": {"CONDITION": _key_or("down arrow", "s")}, "substack": [{"opcode": "motion_changeyby", "inputs": {"DY": -speed}}]},
        {"opcode": "control_if", "inputs": {"CONDITION": _key_or("left arrow", "a")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": -speed}}]},
        {"opcode": "control_if", "inputs": {"CONDITION": _key_or("right arrow", "d")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": speed}}]},
    ]
    tree = [{"opcode": "event_whenflagclicked"}, {"opcode": "control_forever", "substack": loop_body}]
    return add_script(filepath, sprite_name, tree)


@mcp.tool()
def create_collision_handler(
    filepath: str,
    sprite_name: str,
    target_sprite_or_color: str,
    action_blocks: list[dict],
    x: int = 320,
    y: int = 50
) -> str:
    """Adds a continuous collision loop that runs action_blocks whenever sprite_name touches a target sprite or #HEX color."""
    if target_sprite_or_color.startswith("#") and len(target_sprite_or_color) == 7:
        cond = {"type": "boolean_block", "block": {"opcode": "sensing_touchingcolor", "inputs": {"COLOR": target_sprite_or_color}}}
    else:
        cond = {
            "type": "boolean_block",
            "block": {
                "opcode": "sensing_touchingobject",
                "inputs": {"TOUCHINGOBJECTMENU": {"type": "shadow_menu", "opcode": "sensing_touchingobjectmenu", "fields": {"TOUCHINGOBJECTMENU": [target_sprite_or_color, None]}}}
            }
        }

    tree = [
        {"opcode": "event_whenflagclicked"},
        {"opcode": "control_forever", "substack": [{"opcode": "control_if", "inputs": {"CONDITION": cond}, "substack": action_blocks}]}
    ]
    return add_script(filepath, sprite_name, tree, x=x, y=y)


@mcp.tool()
def create_clone_spawner(
    filepath: str,
    sprite_name: str,
    interval_seconds: float = 1.5,
    clone_behavior_blocks: list[dict] | None = None
) -> str:
    """Hides the original sprite, spawns clones every interval_seconds, and runs clone_behavior_blocks when each clone starts."""
    spawner_tree = [
        {"opcode": "event_whenflagclicked"},
        {"opcode": "looks_hide"},
        {
            "opcode": "control_forever",
            "substack": [
                {"opcode": "control_wait", "inputs": {"DURATION": interval_seconds}},
                {"opcode": "control_create_clone_of", "inputs": {"CLONE_OPTION": {"type": "shadow_menu", "opcode": "control_create_clone_of_menu", "fields": {"CLONE_OPTION": ["_myself_", None]}}}}
            ]
        }
    ]
    res1 = add_script(filepath, sprite_name, spawner_tree, x=50, y=50)
    if res1.startswith("Error"):
        return res1

    clone_tree = [{"opcode": "control_start_as_clone"}, {"opcode": "looks_show"}]
    if clone_behavior_blocks:
        clone_tree.extend(clone_behavior_blocks)
    add_script(filepath, sprite_name, clone_tree, x=320, y=50)
    return f"Configured clone spawner and clone behavior on '{sprite_name}'."


@mcp.tool()
def create_enemy_ai(
    filepath: str,
    enemy_sprite: str,
    ai_type: str = "chase",
    target_sprite: str = "Player1",
    speed: int = 3,
    patrol_distance: int = 120,
    detect_radius: int = 180
) -> str:
    """
    Programs ready-to-use Enemy AI behaviors:
    - 'chase': chases target_sprite when within detect_radius pixels.
    - 'patrol': paces back and forth horizontally by patrol_distance pixels.
    - 'turret': aims at target_sprite and spawns clones as projectiles every 1.5s.
    """
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    if ai_type == "patrol":
        steps = max(1, patrol_distance // max(1, speed))
        tree = [
            {"opcode": "event_whenflagclicked"},
            {
                "opcode": "control_forever",
                "substack": [
                    {"opcode": "motion_pointindirection", "inputs": {"DIRECTION": 90}},
                    {"opcode": "control_repeat", "inputs": {"TIMES": steps}, "substack": [{"opcode": "motion_movesteps", "inputs": {"STEPS": speed}}]},
                    {"opcode": "motion_pointindirection", "inputs": {"DIRECTION": -90}},
                    {"opcode": "control_repeat", "inputs": {"TIMES": steps}, "substack": [{"opcode": "motion_movesteps", "inputs": {"STEPS": speed}}]}
                ]
            }
        ]
        return add_script(resolved, enemy_sprite, tree)

    if ai_type == "turret":
        tree = [
            {"opcode": "event_whenflagclicked"},
            {
                "opcode": "control_forever",
                "substack": [
                    {
                        "opcode": "motion_pointtowards",
                        "inputs": {"TOWARDS": {"type": "shadow_menu", "opcode": "motion_pointtowards_menu", "fields": {"TOWARDS": [target_sprite, None]}}}
                    },
                    {"opcode": "control_wait", "inputs": {"DURATION": 1.5}},
                    {"opcode": "control_create_clone_of", "inputs": {"CLONE_OPTION": {"type": "shadow_menu", "opcode": "control_create_clone_of_menu", "fields": {"CLONE_OPTION": ["_myself_", None]}}}}
                ]
            }
        ]
        clone_proj = [
            {"opcode": "control_start_as_clone"},
            {
                "opcode": "control_repeat_until",
                "inputs": {
                    "CONDITION": {
                        "type": "boolean_block",
                        "block": {
                            "opcode": "sensing_touchingobject",
                            "inputs": {"TOUCHINGOBJECTMENU": {"type": "shadow_menu", "opcode": "sensing_touchingobjectmenu", "fields": {"TOUCHINGOBJECTMENU": ["_edge_", None]}}}
                        }
                    }
                },
                "substack": [{"opcode": "motion_movesteps", "inputs": {"STEPS": speed * 2}}]
            },
            {"opcode": "control_delete_this_clone"}
        ]
        add_script(resolved, enemy_sprite, tree, x=50, y=50)
        add_script(resolved, enemy_sprite, clone_proj, x=320, y=50)
        return f"Added 'turret' AI targeting '{target_sprite}' on '{enemy_sprite}'."

    dist_block = {
        "type": "reporter_block",
        "block": {
            "opcode": "sensing_distanceto",
            "inputs": {"DISTANCETOMENU": {"type": "shadow_menu", "opcode": "sensing_distancetomenu", "fields": {"DISTANCETOMENU": [target_sprite, None]}}}
        }
    }
    tree = [
        {"opcode": "event_whenflagclicked"},
        {
            "opcode": "control_forever",
            "substack": [
                {
                    "opcode": "control_if",
                    "inputs": {"CONDITION": {"type": "boolean_block", "block": {"opcode": "operator_lt", "inputs": {"OPERAND1": dist_block, "OPERAND2": detect_radius}}}},
                    "substack": [
                        {
                            "opcode": "motion_pointtowards",
                            "inputs": {"TOWARDS": {"type": "shadow_menu", "opcode": "motion_pointtowards_menu", "fields": {"TOWARDS": [target_sprite, None]}}}
                        },
                        {"opcode": "motion_movesteps", "inputs": {"STEPS": speed}}
                    ]
                }
            ]
        }
    ]
    return add_script(resolved, enemy_sprite, tree)


@mcp.tool()
def add_costume_animator(
    filepath: str,
    sprite_name: str,
    first_costume: str,
    last_costume: str,
    idle_costume: str = "",
    frame_delay: float = 0.1
) -> str:
    """Adds a costume animation loop that cycles frames while moving (arrow/WASD keys) and resets to idle_costume when stopped."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    def _k(k: str) -> dict:
        return {"type": "boolean_block", "block": {"opcode": "sensing_keypressed", "inputs": {"KEY_OPTION": {"type": "shadow_menu", "opcode": "sensing_keyoptions", "fields": {"KEY_OPTION": [k, None]}}}}}

    moving_cond = {
        "type": "boolean_block",
        "block": {
            "opcode": "operator_or",
            "inputs": {
                "OPERAND1": {"type": "boolean_block", "block": {"opcode": "operator_or", "inputs": {"OPERAND1": _k("left arrow"), "OPERAND2": _k("right arrow")}}},
                "OPERAND2": {"type": "boolean_block", "block": {"opcode": "operator_or", "inputs": {"OPERAND1": _k("a"), "OPERAND2": _k("d")}}}
            }
        }
    }

    idle_name = idle_costume or first_costume
    tree = [
        {"opcode": "event_whenflagclicked"},
        {
            "opcode": "control_forever",
            "substack": [
                {
                    "opcode": "control_if_else",
                    "inputs": {"CONDITION": moving_cond},
                    "substack": [
                        {"opcode": "looks_nextcostume"},
                        {"opcode": "control_wait", "inputs": {"DURATION": frame_delay}}
                    ],
                    "substack2": [
                        {
                            "opcode": "looks_switchcostumeto",
                            "inputs": {"COSTUME": {"type": "shadow_menu", "opcode": "looks_costume", "fields": {"COSTUME": [idle_name, None]}}}
                        }
                    ]
                }
            ]
        }
    ]
    return add_script(resolved, sprite_name, tree, x=340, y=320)


@mcp.tool()
def create_dialog_system(
    filepath: str,
    box_sprite_name: str = "DialogBox",
    sample_lines: list[str] | None = None
) -> str:
    """
    Creates an RPG dialog box at the bottom of the screen with typewriter text animation,
    8-bit blip sound, and Space-key advancement.
    """
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    box_svg = (
        '<svg version="1.1" width="460" height="96" viewBox="0 0 460 96" xmlns="http://www.w3.org/2000/svg">'
        '<rect x="2" y="2" width="456" height="92" rx="12" fill="#181825" fill-opacity="0.92" stroke="#CDD6F4" stroke-width="3"/>'
        '<text x="440" y="82" font-family="monospace" font-size="11" fill="#A6ADC8" text-anchor="end">[SPACE]</text></svg>'
    )
    add_custom_svg_sprite(resolved, box_sprite_name, box_svg, x=0, y=-125, rotation_center_x=230, rotation_center_y=48)
    add_synth_sound(resolved, box_sprite_name, "blip", preset="blip", duration=0.05)

    lines_list = json.loads(add_list(resolved, "Dialog_Queue", sample_lines or ["Welcome to the adventure!", "Press SPACE to continue."], target_name="Stage"))
    cur_var = json.loads(add_variable(resolved, "Dialog_Text", "", target_name="Stage"))
    idx_var = json.loads(add_variable(resolved, "_dlg_char", 1, target_name=box_sprite_name))

    l_id = lines_list["list_id"]
    c_id = cur_var["variable_id"]
    i_id = idx_var["variable_id"]
    toggle_monitor(resolved, c_id, "Dialog_Text", visible=True, mode="large", x=25, y=260)

    first_item = {"type": "reporter_block", "block": {"opcode": "data_itemoflist", "fields": {"LIST": ["Dialog_Queue", l_id]}, "inputs": {"INDEX": 1}}}
    tree = [
        {"opcode": "event_whenflagclicked"},
        {"opcode": "looks_hide"},
        {
            "opcode": "control_forever",
            "substack": [
                {
                    "opcode": "control_if",
                    "inputs": {
                        "CONDITION": {
                            "type": "boolean_block",
                            "block": {
                                "opcode": "operator_gt",
                                "inputs": {
                                    "OPERAND1": {"type": "reporter_block", "block": {"opcode": "data_lengthoflist", "fields": {"LIST": ["Dialog_Queue", l_id]}}},
                                    "OPERAND2": 0
                                }
                            }
                        }
                    },
                    "substack": [
                        {"opcode": "looks_show"},
                        {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["Dialog_Text", c_id]}, "inputs": {"VALUE": ""}},
                        {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["_dlg_char", i_id]}, "inputs": {"VALUE": 1}},
                        {
                            "opcode": "control_repeat",
                            "inputs": {"TIMES": {"type": "reporter_block", "block": {"opcode": "operator_length", "inputs": {"STRING": first_item}}}},
                            "substack": [
                                {
                                    "opcode": "data_setvariableto",
                                    "fields": {"VARIABLE": ["Dialog_Text", c_id]},
                                    "inputs": {
                                        "VALUE": {
                                            "type": "reporter_block",
                                            "block": {
                                                "opcode": "operator_join",
                                                "inputs": {
                                                    "STRING1": {"type": "variable", "name": "Dialog_Text", "id": c_id},
                                                    "STRING2": {
                                                        "type": "reporter_block",
                                                        "block": {
                                                            "opcode": "operator_letter_of",
                                                            "inputs": {"LETTER": {"type": "variable", "name": "_dlg_char", "id": i_id}, "STRING": first_item}
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                },
                                {"opcode": "sound_play", "inputs": {"SOUND_MENU": {"type": "shadow_menu", "opcode": "sound_sounds_menu", "fields": {"SOUND_MENU": ["blip", None]}}}},
                                {"opcode": "data_changevariableby", "fields": {"VARIABLE": ["_dlg_char", i_id]}, "inputs": {"VALUE": 1}},
                                {"opcode": "control_wait", "inputs": {"DURATION": 0.03}}
                            ]
                        },
                        {
                            "opcode": "control_wait_until",
                            "inputs": {
                                "CONDITION": {
                                    "type": "boolean_block",
                                    "block": {"opcode": "sensing_keypressed", "inputs": {"KEY_OPTION": {"type": "shadow_menu", "opcode": "sensing_keyoptions", "fields": {"KEY_OPTION": ["space", None]}}}}
                                }
                            }
                        },
                        {"opcode": "data_deleteoflist", "fields": {"LIST": ["Dialog_Queue", l_id]}, "inputs": {"INDEX": 1}},
                        {"opcode": "control_wait", "inputs": {"DURATION": 0.15}}
                    ]
                },
                {
                    "opcode": "control_if",
                    "inputs": {
                        "CONDITION": {
                            "type": "boolean_block",
                            "block": {
                                "opcode": "operator_equals",
                                "inputs": {
                                    "OPERAND1": {"type": "reporter_block", "block": {"opcode": "data_lengthoflist", "fields": {"LIST": ["Dialog_Queue", l_id]}}},
                                    "OPERAND2": 0
                                }
                            }
                        }
                    },
                    "substack": [{"opcode": "looks_hide"}]
                }
            ]
        }
    ]
    add_script(resolved, box_sprite_name, tree)
    return json.dumps({"dialog_sprite": box_sprite_name, "Dialog_Queue_id": l_id, "Dialog_Text_id": c_id})


@mcp.tool()
def create_shop_system(
    filepath: str,
    items: list[dict],
    starting_coins: int = 100
) -> str:
    """
    Creates a Coins variable, an Inventory list, and clickable UI shop buttons that deduct coins and add items.
    items format: [{"name": "Sword", "price": 30, "x": -120, "y": 40}, {"name": "Shield", "price": 50, "x": 120, "y": 40}]
    """
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    coins_var = json.loads(add_variable(resolved, "Coins", starting_coins, target_name="Stage"))
    inv_list = json.loads(add_list(resolved, "Inventory", [], target_name="Stage"))
    c_id = coins_var["variable_id"]
    inv_id = inv_list["list_id"]
    toggle_monitor(resolved, c_id, "Coins", visible=True, mode="default", x=5, y=35)

    created_buttons = []
    for item in items:
        iname = item["name"]
        price = int(item.get("price", 10))
        bx = int(item.get("x", 0))
        by = int(item.get("y", 0))
        btn_sprite = f"Buy_{iname}"

        generate_ui_button(resolved, btn_sprite, f"{iname} (${price})", x=bx, y=by)
        add_synth_sound(resolved, btn_sprite, "coin", preset="coin", duration=0.25)

        buy_tree = [
            {"opcode": "event_whenthisspriteclicked"},
            {
                "opcode": "control_if_else",
                "inputs": {
                    "CONDITION": {
                        "type": "boolean_block",
                        "block": {
                            "opcode": "operator_not",
                            "inputs": {
                                "OPERAND": {
                                    "type": "boolean_block",
                                    "block": {
                                        "opcode": "operator_lt",
                                        "inputs": {"OPERAND1": {"type": "variable", "name": "Coins", "id": c_id}, "OPERAND2": price}
                                    }
                                }
                            }
                        }
                    }
                },
                "substack": [
                    {"opcode": "data_changevariableby", "fields": {"VARIABLE": ["Coins", c_id]}, "inputs": {"VALUE": -price}},
                    {"opcode": "data_addtolist", "fields": {"LIST": ["Inventory", inv_id]}, "inputs": {"ITEM": iname}},
                    {"opcode": "sound_play", "inputs": {"SOUND_MENU": {"type": "shadow_menu", "opcode": "sound_sounds_menu", "fields": {"SOUND_MENU": ["coin", None]}}}},
                    {"opcode": "looks_sayforsecs", "inputs": {"MESSAGE": f"Bought {iname}!", "SECS": 1}}
                ],
                "substack2": [
                    {"opcode": "looks_sayforsecs", "inputs": {"MESSAGE": "Not enough coins!", "SECS": 1}}
                ]
            }
        ]
        add_script(resolved, btn_sprite, buy_tree)
        created_buttons.append(btn_sprite)

    return json.dumps({"Coins_id": c_id, "Inventory_id": inv_id, "buttons": created_buttons})


@mcp.tool()
def create_save_code_system(
    filepath: str,
    variables_to_save: list[dict]
) -> str:
    """
    Creates a 'Save_Code_Output' list and 'save_game' / 'load_game' custom blocks that serialize/deserialize variables separated by '|'.
    variables_to_save format: [{"name": "Coins", "id": "var_xxx"}, {"name": "Level", "id": "var_yyy"}]
    """
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."
    if not variables_to_save:
        return "Error: variables_to_save cannot be empty."

    code_list = json.loads(add_list(resolved, "Save_Code_Output", [], target_name="Stage"))
    list_id = code_list["list_id"]

    expr: Any = {"type": "variable", "name": variables_to_save[0]["name"], "id": variables_to_save[0]["id"]}
    for v in variables_to_save[1:]:
        with_sep = {"type": "reporter_block", "block": {"opcode": "operator_join", "inputs": {"STRING1": expr, "STRING2": "|"}}}
        expr = {"type": "reporter_block", "block": {"opcode": "operator_join", "inputs": {"STRING1": with_sep, "STRING2": {"type": "variable", "name": v["name"], "id": v["id"]}}}}

    save_body = [
        {"opcode": "data_deletealloflist", "fields": {"LIST": ["Save_Code_Output", list_id]}},
        {"opcode": "data_addtolist", "fields": {"LIST": ["Save_Code_Output", list_id]}, "inputs": {"ITEM": expr}}
    ]
    save_res = create_custom_block(resolved, "Stage", "save_game", warp=True, body_blocks=save_body, x=320, y=50)

    idx_var = json.loads(add_variable(resolved, "_sc_i", 1, target_name="Stage"))
    buf_var = json.loads(add_variable(resolved, "_sc_buf", "", target_name="Stage"))
    ch_var = json.loads(add_variable(resolved, "_sc_ch", "", target_name="Stage"))
    slot_var = json.loads(add_variable(resolved, "_sc_slot", 1, target_name="Stage"))

    i_id, b_id, ch_id, s_id = idx_var["variable_id"], buf_var["variable_id"], ch_var["variable_id"], slot_var["variable_id"]
    code_arg = {"type": "reporter_block", "block": {"opcode": "argument_reporter_string_number", "fields": {"VALUE": ["code", None]}}}

    assign_chain: list[dict] = []
    for idx_v, v in enumerate(variables_to_save, start=1):
        assign_chain.append({
            "opcode": "control_if",
            "inputs": {"CONDITION": {"type": "boolean_block", "block": {"opcode": "operator_equals", "inputs": {"OPERAND1": {"type": "variable", "name": "_sc_slot", "id": s_id}, "OPERAND2": idx_v}}}},
            "substack": [{"opcode": "data_setvariableto", "fields": {"VARIABLE": [v["name"], v["id"]]}, "inputs": {"VALUE": {"type": "variable", "name": "_sc_buf", "id": b_id}}}]
        })

    load_body = [
        {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["_sc_i", i_id]}, "inputs": {"VALUE": 1}},
        {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["_sc_buf", b_id]}, "inputs": {"VALUE": ""}},
        {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["_sc_slot", s_id]}, "inputs": {"VALUE": 1}},
        {
            "opcode": "control_repeat",
            "inputs": {"TIMES": {"type": "reporter_block", "block": {"opcode": "operator_length", "inputs": {"STRING": code_arg}}}},
            "substack": [
                {
                    "opcode": "data_setvariableto",
                    "fields": {"VARIABLE": ["_sc_ch", ch_id]},
                    "inputs": {"VALUE": {"type": "reporter_block", "block": {"opcode": "operator_letter_of", "inputs": {"LETTER": {"type": "variable", "name": "_sc_i", "id": i_id}, "STRING": code_arg}}}}
                },
                {
                    "opcode": "control_if_else",
                    "inputs": {"CONDITION": {"type": "boolean_block", "block": {"opcode": "operator_equals", "inputs": {"OPERAND1": {"type": "variable", "name": "_sc_ch", "id": ch_id}, "OPERAND2": "|"}}}},
                    "substack": assign_chain + [
                        {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["_sc_buf", b_id]}, "inputs": {"VALUE": ""}},
                        {"opcode": "data_changevariableby", "fields": {"VARIABLE": ["_sc_slot", s_id]}, "inputs": {"VALUE": 1}}
                    ],
                    "substack2": [
                        {
                            "opcode": "data_setvariableto",
                            "fields": {"VARIABLE": ["_sc_buf", b_id]},
                            "inputs": {
                                "VALUE": {
                                    "type": "reporter_block",
                                    "block": {"opcode": "operator_join", "inputs": {"STRING1": {"type": "variable", "name": "_sc_buf", "id": b_id}, "STRING2": {"type": "variable", "name": "_sc_ch", "id": ch_id}}}
                                }
                            }
                        }
                    ]
                },
                {"opcode": "data_changevariableby", "fields": {"VARIABLE": ["_sc_i", i_id]}, "inputs": {"VALUE": 1}}
            ]
        }
    ] + assign_chain

    load_res = create_custom_block(resolved, "Stage", "load_game", params=[{"name": "code", "type": "number_or_text"}], warp=True, body_blocks=load_body, x=320, y=220)
    return json.dumps({"Save_Code_Output_id": list_id, "save_block": json.loads(save_res), "load_block": json.loads(load_res)})


@mcp.tool()
def create_screen_transition(
    filepath: str,
    broadcast_name: str = "Change_Scene",
    fade_color: str = "#000000"
) -> str:
    """Creates a full-screen fade-in/fade-out overlay sprite triggered when receiving broadcast_name."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    bcast = json.loads(add_broadcast(resolved, broadcast_name))
    bcast_id = bcast["broadcast_id"]

    overlay_svg = f'<svg version="1.1" width="480" height="360" viewBox="0 0 480 360" xmlns="http://www.w3.org/2000/svg"><rect width="480" height="360" fill="{fade_color}"/></svg>'
    add_custom_svg_sprite(resolved, "ScreenTransition", overlay_svg, x=0, y=0, rotation_center_x=240, rotation_center_y=180)
    reorder_sprite_layer(resolved, "ScreenTransition", layer_action="front")

    init_tree = [
        {"opcode": "event_whenflagclicked"},
        {"opcode": "looks_seteffectto", "fields": {"EFFECT": ["GHOST", None]}, "inputs": {"VALUE": 100}},
        {"opcode": "looks_hide"}
    ]
    fade_tree = [
        {"opcode": "event_whenbroadcastreceived", "fields": {"BROADCAST_OPTION": [broadcast_name, bcast_id]}},
        {"opcode": "looks_gotofrontback", "fields": {"FRONT_BACK": ["front", None]}},
        {"opcode": "looks_show"},
        {"opcode": "control_repeat", "inputs": {"TIMES": 10}, "substack": [{"opcode": "looks_changeeffectby", "fields": {"EFFECT": ["GHOST", None]}, "inputs": {"CHANGE": -10}}]},
        {"opcode": "looks_nextbackdrop"},
        {"opcode": "control_repeat", "inputs": {"TIMES": 10}, "substack": [{"opcode": "looks_changeeffectby", "fields": {"EFFECT": ["GHOST", None]}, "inputs": {"CHANGE": 10}}]},
        {"opcode": "looks_hide"}
    ]
    add_script(resolved, "ScreenTransition", init_tree, x=50, y=50)
    add_script(resolved, "ScreenTransition", fade_tree, x=320, y=50)
    return f"Created ScreenTransition sprite listening to broadcast '{broadcast_name}'."


@mcp.tool()
def create_camera_system(filepath: str, follow_sprite: str, smooth_factor: float = 0.2) -> str:
    """Creates global CAMERA_X and CAMERA_Y variables and adds a smooth camera follow script to follow_sprite."""
    cx = json.loads(add_variable(filepath, "CAMERA_X", 0, target_name="Stage"))
    if "Error" in cx:
        return str(cx)
    cy = json.loads(add_variable(filepath, "CAMERA_Y", 0, target_name="Stage"))

    cx_id, cy_id = cx["variable_id"], cy["variable_id"]
    cam_loop = [
        {
            "opcode": "data_changevariableby",
            "fields": {"VARIABLE": ["CAMERA_X", cx_id]},
            "inputs": {
                "VALUE": {
                    "type": "reporter_block",
                    "block": {
                        "opcode": "operator_multiply",
                        "inputs": {
                            "NUM1": {
                                "type": "reporter_block",
                                "block": {
                                    "opcode": "operator_subtract",
                                    "inputs": {
                                        "NUM1": {"type": "reporter_block", "block": {"opcode": "motion_xposition"}},
                                        "NUM2": {"type": "variable", "name": "CAMERA_X", "id": cx_id}
                                    }
                                }
                            },
                            "NUM2": smooth_factor
                        }
                    }
                }
            }
        },
        {
            "opcode": "data_changevariableby",
            "fields": {"VARIABLE": ["CAMERA_Y", cy_id]},
            "inputs": {
                "VALUE": {
                    "type": "reporter_block",
                    "block": {
                        "opcode": "operator_multiply",
                        "inputs": {
                            "NUM1": {
                                "type": "reporter_block",
                                "block": {
                                    "opcode": "operator_subtract",
                                    "inputs": {
                                        "NUM1": {"type": "reporter_block", "block": {"opcode": "motion_yposition"}},
                                        "NUM2": {"type": "variable", "name": "CAMERA_Y", "id": cy_id}
                                    }
                                }
                            },
                            "NUM2": smooth_factor
                        }
                    }
                }
            }
        }
    ]
    tree = [
        {"opcode": "event_whenflagclicked"},
        {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["CAMERA_X", cx_id]}, "inputs": {"VALUE": 0}},
        {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["CAMERA_Y", cy_id]}, "inputs": {"VALUE": 0}},
        {"opcode": "control_forever", "substack": cam_loop}
    ]
    add_script(filepath, follow_sprite, tree, x=550, y=50)
    return json.dumps({"CAMERA_X_id": cx_id, "CAMERA_Y_id": cy_id, "following": follow_sprite})


@mcp.tool()
def create_fps_counter(filepath: str) -> str:
    """Adds a visible 'FPS' variable and a real-time frame rate counter script on the Stage."""
    fps_var = json.loads(add_variable(filepath, "FPS", 60, target_name="Stage"))
    if "Error" in fps_var:
        return str(fps_var)
    fps_id = fps_var["variable_id"]
    toggle_monitor(filepath, fps_id, "FPS", visible=True, mode="default", x=5, y=5)

    tree = [
        {"opcode": "event_whenflagclicked"},
        {
            "opcode": "control_forever",
            "substack": [
                {
                    "opcode": "data_setvariableto",
                    "fields": {"VARIABLE": ["FPS", fps_id]},
                    "inputs": {
                        "VALUE": {
                            "type": "reporter_block",
                            "block": {
                                "opcode": "operator_round",
                                "inputs": {
                                    "NUM": {
                                        "type": "reporter_block",
                                        "block": {
                                            "opcode": "operator_divide",
                                            "inputs": {
                                                "NUM1": 1,
                                                "NUM2": {"type": "reporter_block", "block": {"opcode": "sensing_timer"}}
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                },
                {"opcode": "sensing_resettimer"}
            ]
        }
    ]
    add_script(filepath, "Stage", tree, x=50, y=220)
    return "Added live FPS counter to Stage."


@mcp.tool()
def create_multiplayer_system(
    filepath: str,
    mode: str = "local",
    player1_sprite: str = "Player1",
    player2_sprite: str = "Player2",
    speed: int = 5
) -> str:
    """
    Sets up a 2-player multiplayer system in the project.
    - mode='local': Player 1 uses WASD, Player 2 (cloned/created) uses Arrow keys on the same keyboard.
    - mode='cloud': Creates real Scratch Cloud Variables (☁ P1_X, ☁ P1_Y, ☁ P2_X, ☁ P2_Y) and syncs positions online.
    """
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)

    if not _get_target(project_data, player1_sprite):
        create_sprite(resolved, player1_sprite, shape="square", color="#4C97FF", x=-80, y=0)
    if not _get_target(project_data, player2_sprite):
        project_data, assets = _load_sb3(resolved)
        if _get_target(project_data, player1_sprite):
            duplicate_sprite(resolved, player1_sprite, player2_sprite, x=80, y=0)
        else:
            create_sprite(resolved, player2_sprite, shape="square", color="#FF4C4C", x=80, y=0)

    def _single_key(key_name: str) -> dict:
        return {
            "type": "boolean_block",
            "block": {
                "opcode": "sensing_keypressed",
                "inputs": {
                    "KEY_OPTION": {
                        "type": "shadow_menu",
                        "opcode": "sensing_keyoptions",
                        "fields": {"KEY_OPTION": [key_name, None]}
                    }
                }
            }
        }

    if mode == "cloud":
        project_data, assets = _load_sb3(resolved)
        stage = _get_target(project_data, "Stage")

        cloud_vars = {}
        for vname in ("☁ P1_X", "☁ P1_Y", "☁ P2_X", "☁ P2_Y"):
            vid = f"cloud_{_uid()[:10]}"
            stage["variables"][vid] = [vname, 0, True]
            cloud_vars[vname] = vid

        _save_sb3(resolved, project_data, assets)

        slot_var = json.loads(add_variable(resolved, "Local_Player_Slot", 1, target_name="Stage"))
        slot_id = slot_var["variable_id"]
        toggle_monitor(resolved, slot_id, "Local_Player_Slot", visible=True, mode="slider", x=5, y=35, slider_min=1, slider_max=2)

        p1_tree = [
            {"opcode": "event_whenflagclicked"},
            {
                "opcode": "control_forever",
                "substack": [
                    {
                        "opcode": "control_if_else",
                        "inputs": {
                            "CONDITION": {
                                "type": "boolean_block",
                                "block": {
                                    "opcode": "operator_equals",
                                    "inputs": {
                                        "OPERAND1": {"type": "variable", "name": "Local_Player_Slot", "id": slot_id},
                                        "OPERAND2": "1"
                                    }
                                }
                            }
                        },
                        "substack": [
                            {"opcode": "control_if", "inputs": {"CONDITION": _single_key("w")}, "substack": [{"opcode": "motion_changeyby", "inputs": {"DY": speed}}]},
                            {"opcode": "control_if", "inputs": {"CONDITION": _single_key("s")}, "substack": [{"opcode": "motion_changeyby", "inputs": {"DY": -speed}}]},
                            {"opcode": "control_if", "inputs": {"CONDITION": _single_key("a")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": -speed}}]},
                            {"opcode": "control_if", "inputs": {"CONDITION": _single_key("d")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": speed}}]},
                            {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["☁ P1_X", cloud_vars["☁ P1_X"]]}, "inputs": {"VALUE": {"type": "reporter_block", "block": {"opcode": "motion_xposition"}}}},
                            {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["☁ P1_Y", cloud_vars["☁ P1_Y"]]}, "inputs": {"VALUE": {"type": "reporter_block", "block": {"opcode": "motion_yposition"}}}}
                        ],
                        "substack2": [
                            {
                                "opcode": "motion_gotoxy",
                                "inputs": {
                                    "X": {"type": "variable", "name": "☁ P1_X", "id": cloud_vars["☁ P1_X"]},
                                    "Y": {"type": "variable", "name": "☁ P1_Y", "id": cloud_vars["☁ P1_Y"]}
                                }
                            }
                        ]
                    }
                ]
            }
        ]

        p2_tree = [
            {"opcode": "event_whenflagclicked"},
            {
                "opcode": "control_forever",
                "substack": [
                    {
                        "opcode": "control_if_else",
                        "inputs": {
                            "CONDITION": {
                                "type": "boolean_block",
                                "block": {
                                    "opcode": "operator_equals",
                                    "inputs": {
                                        "OPERAND1": {"type": "variable", "name": "Local_Player_Slot", "id": slot_id},
                                        "OPERAND2": "2"
                                    }
                                }
                            }
                        },
                        "substack": [
                            {"opcode": "control_if", "inputs": {"CONDITION": _single_key("up arrow")}, "substack": [{"opcode": "motion_changeyby", "inputs": {"DY": speed}}]},
                            {"opcode": "control_if", "inputs": {"CONDITION": _single_key("down arrow")}, "substack": [{"opcode": "motion_changeyby", "inputs": {"DY": -speed}}]},
                            {"opcode": "control_if", "inputs": {"CONDITION": _single_key("left arrow")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": -speed}}]},
                            {"opcode": "control_if", "inputs": {"CONDITION": _single_key("right arrow")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": speed}}]},
                            {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["☁ P2_X", cloud_vars["☁ P2_X"]]}, "inputs": {"VALUE": {"type": "reporter_block", "block": {"opcode": "motion_xposition"}}}},
                            {"opcode": "data_setvariableto", "fields": {"VARIABLE": ["☁ P2_Y", cloud_vars["☁ P2_Y"]]}, "inputs": {"VALUE": {"type": "reporter_block", "block": {"opcode": "motion_yposition"}}}}
                        ],
                        "substack2": [
                            {
                                "opcode": "motion_gotoxy",
                                "inputs": {
                                    "X": {"type": "variable", "name": "☁ P2_X", "id": cloud_vars["☁ P2_X"]},
                                    "Y": {"type": "variable", "name": "☁ P2_Y", "id": cloud_vars["☁ P2_Y"]}
                                }
                            }
                        ]
                    }
                ]
            }
        ]

        add_script(resolved, player1_sprite, p1_tree, x=50, y=50)
        add_script(resolved, player2_sprite, p2_tree, x=50, y=50)
        return f"Created Online Cloud Multiplayer system for '{player1_sprite}' and '{player2_sprite}'."

    p1_local = [
        {"opcode": "event_whenflagclicked"},
        {
            "opcode": "control_forever",
            "substack": [
                {"opcode": "control_if", "inputs": {"CONDITION": _single_key("w")}, "substack": [{"opcode": "motion_changeyby", "inputs": {"DY": speed}}]},
                {"opcode": "control_if", "inputs": {"CONDITION": _single_key("s")}, "substack": [{"opcode": "motion_changeyby", "inputs": {"DY": -speed}}]},
                {"opcode": "control_if", "inputs": {"CONDITION": _single_key("a")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": -speed}}]},
                {"opcode": "control_if", "inputs": {"CONDITION": _single_key("d")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": speed}}]}
            ]
        }
    ]
    p2_local = [
        {"opcode": "event_whenflagclicked"},
        {
            "opcode": "control_forever",
            "substack": [
                {"opcode": "control_if", "inputs": {"CONDITION": _single_key("up arrow")}, "substack": [{"opcode": "motion_changeyby", "inputs": {"DY": speed}}]},
                {"opcode": "control_if", "inputs": {"CONDITION": _single_key("down arrow")}, "substack": [{"opcode": "motion_changeyby", "inputs": {"DY": -speed}}]},
                {"opcode": "control_if", "inputs": {"CONDITION": _single_key("left arrow")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": -speed}}]},
                {"opcode": "control_if", "inputs": {"CONDITION": _single_key("right arrow")}, "substack": [{"opcode": "motion_changexby", "inputs": {"DX": speed}}]}
            ]
        }
    ]
    add_script(resolved, player1_sprite, p1_local, x=50, y=50)
    add_script(resolved, player2_sprite, p2_local, x=50, y=50)
    return f"Created Local 2-Player Multiplayer system: '{player1_sprite}' (WASD) and '{player2_sprite}' (Arrow keys)."


@mcp.tool()
def add_raw_blocks(filepath: str, target_name: str, blocks_dict: dict) -> str:
    """Merges a raw Scratch 3.0 project.json blocks dictionary directly into a sprite or Stage."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    target["blocks"].update(blocks_dict)
    _save_sb3(resolved, project_data, assets)
    return f"Merged {len(blocks_dict)} raw blocks into '{target_name}'."


# ==========================================
# 5. ORGANIZATION, CLEANUP, AUDIT & MERGE
# ==========================================

@mcp.tool()
def clean_unused_assets(filepath: str) -> str:
    """Removes orphaned .svg/.png/.wav/.mp3 files inside the .sb3 archive that are no longer referenced by any costume or sound."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    used_files = set()
    for t in project_data["targets"]:
        for c in t["costumes"]:
            used_files.add(c["md5ext"])
        for s in t["sounds"]:
            used_files.add(s["md5ext"])

    removed = [name for name in list(assets.keys()) if name not in used_files]
    for name in removed:
        del assets[name]

    _save_sb3(resolved, project_data, assets)
    return f"Cleaned {len(removed)} unused asset file(s) from {resolved}."


@mcp.tool()
def add_sticky_comment(
    filepath: str,
    target_name: str,
    text: str,
    block_id: str | None = None,
    x: int = 50,
    y: int = 250
) -> str:
    """Adds a documentation comment note inside a sprite or Stage workspace (optionally attached to a block_id)."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    cid = _uid()
    target["comments"][cid] = {
        "blockId": block_id,
        "x": x,
        "y": y,
        "width": 220,
        "height": 120,
        "minimized": False,
        "text": text
    }
    _save_sb3(resolved, project_data, assets)
    return f"Added comment '{cid}' to '{target_name}'."


@mcp.tool()
def auto_layout_blocks(filepath: str, target_name: str, columns: int = 2, spacing_x: int = 340, spacing_y: int = 280) -> str:
    """Arranges all top-level scripts on a sprite or Stage into a clean grid so blocks never overlap."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    top_blocks = [b for b in target["blocks"].values() if b.get("topLevel")]
    for idx, block in enumerate(top_blocks):
        col = idx % max(1, columns)
        row = idx // max(1, columns)
        block["x"] = 50 + col * spacing_x
        block["y"] = 50 + row * spacing_y

    _save_sb3(resolved, project_data, assets)
    return f"Arranged {len(top_blocks)} scripts into a {columns}-column grid on '{target_name}'."


@mcp.tool()
def rename_element(
    filepath: str,
    element_type: str,
    target_name: str,
    old_name_or_id: str,
    new_name: str
) -> str:
    """Renames a 'sprite', 'costume', 'sound', 'variable', or 'list' safely."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    if element_type == "sprite":
        if target.get("isStage"):
            return "Error: Cannot rename Stage."
        target["name"] = new_name
    elif element_type == "costume":
        c = next((x for x in target["costumes"] if x["name"] == old_name_or_id), None)
        if not c:
            return f"Error: Costume '{old_name_or_id}' not found."
        c["name"] = new_name
    elif element_type == "sound":
        s = next((x for x in target["sounds"] if x["name"] == old_name_or_id), None)
        if not s:
            return f"Error: Sound '{old_name_or_id}' not found."
        s["name"] = new_name
    elif element_type == "variable":
        if old_name_or_id not in target["variables"]:
            return f"Error: Variable ID '{old_name_or_id}' not found."
        target["variables"][old_name_or_id][0] = new_name
    elif element_type == "list":
        if old_name_or_id not in target["lists"]:
            return f"Error: List ID '{old_name_or_id}' not found."
        target["lists"][old_name_or_id][0] = new_name
    else:
        return f"Error: Unsupported element_type '{element_type}'."

    _save_sb3(resolved, project_data, assets)
    return f"Renamed {element_type} '{old_name_or_id}' to '{new_name}'."


@mcp.tool()
def validate_project(filepath: str) -> str:
    """Audits the .sb3 archive for missing MD5 assets, broken block links, or unregistered extensions."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)
    issues = []
    registered_exts = set(project_data.get("extensions", []))

    for t in project_data["targets"]:
        tname = t["name"]
        for c in t["costumes"]:
            if c["md5ext"] not in assets:
                issues.append(f"[{tname}] Missing costume asset file: {c['md5ext']}")
        for s in t["sounds"]:
            if s["md5ext"] not in assets:
                issues.append(f"[{tname}] Missing sound asset file: {s['md5ext']}")

        blocks = t.get("blocks", {})
        for bid, b in blocks.items():
            op = b.get("opcode", "")
            prefix = op.split("_")[0] if "_" in op else ""
            if prefix in OFFICIAL_EXTENSIONS and prefix not in registered_exts:
                issues.append(f"[{tname}] Block '{op}' uses extension '{prefix}', which is not enabled in project extensions.")
            if b.get("next") and b["next"] not in blocks:
                issues.append(f"[{tname}] Block '{bid}' points to missing next block '{b['next']}'.")

    if not issues:
        return f"Validation passed: 0 issues found in {resolved}."
    return "Validation found issues:\n- " + "\n- ".join(issues)


@mcp.tool()
def export_project_json(filepath: str, output_json_path: str) -> str:
    """Extracts the internal project.json from an .sb3 file to a standalone formatted .json file for inspection."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, _ = _load_sb3(resolved)
    out_resolved = _resolve_path(output_json_path)
    with open(out_resolved, "w", encoding="utf-8") as f:
        json.dump(project_data, f, indent=2, ensure_ascii=False)
    return f"Exported project.json to {out_resolved}"


@mcp.tool()
def merge_projects(target_filepath: str, source_filepath: str) -> str:
    """Imports all sprites, costumes, sounds, and extensions from source_filepath (.sb3) into target_filepath (.sb3)."""
    t_path = _resolve_path(target_filepath)
    s_path = _resolve_path(source_filepath)
    if not os.path.exists(t_path) or not os.path.exists(s_path):
        return "Error: Both target_filepath and source_filepath must exist."

    t_data, t_assets = _load_sb3(t_path)
    s_data, s_assets = _load_sb3(s_path)

    for ext in s_data.get("extensions", []):
        if ext not in t_data.setdefault("extensions", []):
            t_data["extensions"].append(ext)
    t_data.setdefault("extensionURLs", {}).update(s_data.get("extensionURLs", {}))

    existing_names = {t["name"] for t in t_data["targets"]}
    imported_count = 0

    for target in s_data["targets"]:
        if target.get("isStage"):
            continue
        cloned = copy.deepcopy(target)
        base_name = cloned["name"]
        counter = 2
        while cloned["name"] in existing_names:
            cloned["name"] = f"{base_name}_{counter}"
            counter += 1
        existing_names.add(cloned["name"])
        cloned["layerOrder"] = len(t_data["targets"])
        t_data["targets"].append(cloned)
        imported_count += 1

    t_assets.update(s_assets)
    _save_sb3(t_path, t_data, t_assets)
    return f"Merged {imported_count} sprites and assets from {s_path} into {t_path}."


@mcp.tool()
def inspect_project(filepath: str) -> str:
    """Returns a summary of the project's extensions, sprites, costumes, sounds, variables, lists, and broadcasts."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, _ = _load_sb3(resolved)
    summary = {
        "extensions": project_data.get("extensions", []),
        "extensionURLs": project_data.get("extensionURLs", {}),
        "targets": [
            {
                "name": t["name"],
                "isStage": t["isStage"],
                "costumes": [c["name"] for c in t["costumes"]],
                "sounds": [s["name"] for s in t["sounds"]],
                "variables": t["variables"],
                "lists": t["lists"],
                "broadcasts": t["broadcasts"],
                "block_count": len(t["blocks"])
            }
            for t in project_data["targets"]
        ]
    }
    return json.dumps(summary, indent=2)


@mcp.tool()
def read_sprite_scripts(filepath: str, target_name: str) -> str:
    """Reads and formats all existing scripts and block chains on a sprite or Stage for inspection or debugging."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, _ = _load_sb3(resolved)
    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    blocks = target.get("blocks", {})

    def _describe_block(bid: str, depth: int = 0) -> list[str]:
        if bid not in blocks or depth > 30:
            return []
        b = blocks[bid]
        indent = "  " * depth
        line = f"{indent}[{bid}] {b['opcode']}"
        if b.get("fields"):
            line += f" fields={b['fields']}"
        if b.get("inputs"):
            simple_inps = {k: v for k, v in b["inputs"].items() if k not in ("SUBSTACK", "SUBSTACK2")}
            if simple_inps:
                line += f" inputs={simple_inps}"
        out = [line]
        if "SUBSTACK" in b.get("inputs", {}) and len(b["inputs"]["SUBSTACK"]) > 1:
            sub_id = b["inputs"]["SUBSTACK"][1]
            if isinstance(sub_id, str):
                out.append(f"{indent}  {{SUBSTACK}}:")
                out.extend(_describe_block(sub_id, depth + 2))
        if "SUBSTACK2" in b.get("inputs", {}) and len(b["inputs"]["SUBSTACK2"]) > 1:
            sub2_id = b["inputs"]["SUBSTACK2"][1]
            if isinstance(sub2_id, str):
                out.append(f"{indent}  {{ELSE}}:")
                out.extend(_describe_block(sub2_id, depth + 2))
        if b.get("next"):
            out.extend(_describe_block(b["next"], depth))
        return out

    top_blocks = [bid for bid, b in blocks.items() if b.get("topLevel")]
    if not top_blocks:
        return f"No scripts found on '{target_name}'."

    lines = [f"Scripts on '{target_name}':"]
    for idx, t_id in enumerate(top_blocks, 1):
        lines.append(f"\n--- Script #{idx} (root_id: {t_id}) ---")
        lines.extend(_describe_block(t_id))
    return "\n".join(lines)


@mcp.tool()
def delete_element(filepath: str, element_type: str, target_name: str, element_id_or_name: str = "") -> str:
    """Deletes a specific 'sprite', 'costume', 'sound', 'variable', 'list', or 'script' from the project."""
    resolved = _resolve_path(filepath)
    if not os.path.exists(resolved):
        return f"Error: File {resolved} not found."

    project_data, assets = _load_sb3(resolved)

    if element_type == "sprite":
        before = len(project_data["targets"])
        project_data["targets"] = [t for t in project_data["targets"] if not (not t["isStage"] and t["name"] == target_name)]
        if len(project_data["targets"]) == before:
            return f"Error: Sprite '{target_name}' not found."
        _save_sb3(resolved, project_data, assets)
        return f"Deleted sprite '{target_name}'."

    target = _get_target(project_data, target_name)
    if not target:
        return f"Error: Target '{target_name}' not found."

    if element_type == "costume":
        if len(target["costumes"]) <= 1:
            return "Error: Cannot delete the only remaining costume on a target."
        before = len(target["costumes"])
        target["costumes"] = [c for c in target["costumes"] if c["name"] != element_id_or_name]
        if len(target["costumes"]) == before:
            return f"Error: Costume '{element_id_or_name}' not found."
        target["currentCostume"] = 0
    elif element_type == "sound":
        before = len(target["sounds"])
        target["sounds"] = [s for s in target["sounds"] if s["name"] != element_id_or_name]
        if len(target["sounds"]) == before:
            return f"Error: Sound '{element_id_or_name}' not found."
    elif element_type == "variable":
        if element_id_or_name in target["variables"]:
            del target["variables"][element_id_or_name]
        else:
            return f"Error: Variable ID '{element_id_or_name}' not found."
    elif element_type == "list":
        if element_id_or_name in target["lists"]:
            del target["lists"][element_id_or_name]
        else:
            return f"Error: List ID '{element_id_or_name}' not found."
    elif element_type == "script":
        blocks = target["blocks"]
        if element_id_or_name not in blocks:
            return f"Error: Script root block '{element_id_or_name}' not found."

        def _collect_descendants(bid: str, acc: set[str]):
            if not bid or bid not in blocks or bid in acc:
                return
            acc.add(bid)
            b = blocks[bid]
            _collect_descendants(b.get("next"), acc)
            for inp in b.get("inputs", {}).values():
                if isinstance(inp, list):
                    for item in inp[1:]:
                        if isinstance(item, str) and item in blocks:
                            _collect_descendants(item, acc)

        to_remove: set[str] = set()
        _collect_descendants(element_id_or_name, to_remove)
        for bid in to_remove:
            del blocks[bid]
    else:
        return f"Error: Unknown element_type '{element_type}'."

    _save_sb3(resolved, project_data, assets)
    return f"Deleted {element_type} '{element_id_or_name}' from '{target_name}'."


@mcp.tool()
def undo_last_change(filepath: str) -> str:
    """Restores the .sb3 project from its automatic .bak backup created before the last modification."""
    resolved = _resolve_path(filepath)
    backup_path = f"{resolved}.bak"
    if not os.path.exists(backup_path):
        return f"Error: No backup found at {backup_path}."
    shutil.copy2(backup_path, resolved)
    return f"Restored {resolved} from backup."


if __name__ == "__main__":
    mcp.run()