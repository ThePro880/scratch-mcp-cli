import os
import server

def run(tool, *args, **kwargs):
    fn = tool.fn if hasattr(tool, "fn") else tool
    return fn(*args, **kwargs)

os.makedirs("examples", exist_ok=True)

# 1. Platformer Example
p1 = os.path.join("examples", "platformer_demo.sb3")
run(server.create_scratch_project, p1)
run(server.configure_turbowarp, p1, framerate=60, disable_fencing=True)
run(
    server.generate_tilemap_backdrop,
    p1,
    "Level1",
    rows=[
        "................",
        "................",
        "......GGGG......",
        "................",
        "..GGGG....GGGG..",
        "................",
        "GGGGGGGGGGGGGGGG",
        "DDDDDDDDDDDDDDDD"
    ],
    palette={"G": "#2ECC71", "D": "#8E5A2B"},
    bg_color="#87CEEB"
)
run(
    server.add_pixel_art_sprite,
    p1,
    "Player",
    rows=[
        "..RRRR..",
        ".RRRRRR.",
        ".FFBBFF.",
        ".FFFFFF.",
        "..BBBB..",
        ".BBBBBB.",
        ".BB..BB.",
        ".DD..DD."
    ],
    palette={"R": "#E74C3C", "F": "#F5CBA7", "B": "#3498DB", "D": "#2C3E50"},
    pixel_size=4,
    x=-160,
    y=-40
)
run(server.create_keyboard_movement, p1, "Player", mode="platformer", speed=5, jump_force=13, ground_color="#2ECC71")
run(server.add_synth_sound, p1, "Player", "jump", preset="jump")
run(server.create_fps_counter, p1)
run(server.auto_layout_blocks, p1, "Player")

# 2. Pen Whiteboard Example
p2 = os.path.join("examples", "pen_whiteboard.sb3")
run(server.create_scratch_project, p2)
run(server.add_extension, p2, "pen")
run(server.create_sprite, p2, "Brush", shape="circle", color="#4C97FF", x=0, y=0)
run(server.configure_sprite, p2, "Brush", size=25)
run(server.add_script, p2, "Brush", [
    {"opcode": "event_whenflagclicked"},
    {"opcode": "pen_clear"},
    {"opcode": "pen_setPenSizeTo", "inputs": {"SIZE": 5}},
    {
        "opcode": "control_forever",
        "substack": [
            {"opcode": "motion_goto", "inputs": {"TO": {"type": "shadow_menu", "opcode": "motion_goto_menu", "fields": {"TO": ["_mouse_", None]}}}},
            {
                "opcode": "control_if_else",
                "inputs": {"CONDITION": {"type": "boolean_block", "block": {"opcode": "sensing_mousedown"}}},
                "substack": [{"opcode": "pen_penDown"}],
                "substack2": [{"opcode": "pen_penUp"}]
            },
            {
                "opcode": "control_if",
                "inputs": {"CONDITION": {"type": "boolean_block", "block": {"opcode": "sensing_keypressed", "inputs": {"KEY_OPTION": {"type": "shadow_menu", "opcode": "sensing_keyoptions", "fields": {"KEY_OPTION": ["space", None]}}}}}},
                "substack": [{"opcode": "pen_clear"}]
            }
        ]
    }
])

# 3. Cloud Multiplayer Example
p3 = os.path.join("examples", "cloud_multiplayer.sb3")
run(server.create_scratch_project, p3)
run(server.configure_turbowarp, p3, framerate=60)
run(server.add_gradient_backdrop, p3, "Arena", top_color="#141E30", bottom_color="#243B55")
run(server.create_multiplayer_system, p3, mode="cloud", player1_sprite="Player1", player2_sprite="Player2", speed=6)

print("Generated 3 example .sb3 projects inside ./examples/")