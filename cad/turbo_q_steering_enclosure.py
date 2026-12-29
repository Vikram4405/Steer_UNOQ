from build123d import *

# ==============================================================================
# TURBO Q — Parametric 3D-Printable F1-Yoke Steering Wheel Enclosure (Rev 2)
# Matches the user's exact physical layout photo:
#   - Center-Bottom : Arduino UNO Q (68.6 x 53.3 mm)
#       * 8x13 LED Matrix EXPOSED in lower-right quadrant of UNO Q
#       * USB-C cable pass-through hole on the left side of UNO Q (to rear power bank)
#   - Top-Center    : Modulino Pixels (0 deg)        — EXPOSED 8-LED shift bar window
#   - Left-Top      : Modulino Movement/Accel (0 deg) — Protected inside shell
#   - Left-Bottom   : Modulino Knob (-32 deg)        — EXPOSED Ø19 mm rotary shaft cutout
#   - Right-Top     : Modulino Buzzer (0 deg)        — Protected + acoustic sound grille
#   - Right-Bottom  : Modulino Buttons (+24 deg)     — EXPOSED A/B/C buttons + LEDs window
# ==============================================================================

# --- Parametric Dimensions (mm) ---
WHEEL_W = 276.0
WHEEL_H = 146.0
WALL_T = 3.2
FLOOR_T = 2.6
CAVITY_H = 16.0
BASE_H = FLOOR_T + CAVITY_H    # 18.6 mm
LID_T = 2.6
TOTAL_H = BASE_H + LID_T       # 21.2 mm
BOSS_OD = 6.0
BOSS_ID = 2.7                  # M3 pilot / heat-set insert
STANDOFF_H = 5.0
LID_CLEARANCE = 0.25

# Arduino UNO Q (Center-Bottom, matching photo)
UNO_X, UNO_Y = 0.0, -22.0
UNO_W, UNO_H = 68.6, 53.3
UNO_HOLES = [
    (-UNO_W / 2 + 14.0, -UNO_H / 2 + 2.5),
    (-UNO_W / 2 + 15.2,  UNO_H / 2 - 2.5),
    ( UNO_W / 2 - 2.6,  -UNO_H / 2 + 7.6),
    ( UNO_W / 2 - 2.6,  -UNO_H / 2 + 35.6),
]

# Modulino PCB footprint (41.0 x 25.4 mm, 33.0 x 17.4 mm M3 hole pattern)
MOD_HX, MOD_HY = 16.5, 8.7

# Exact photo layout: (x, y, angle_deg, name)
MODULINOS = [
    (  0.0,  46.0,   0.0, "pixels"),    # Center-Top (EXPOSED)
    (-88.0,  34.0,   0.0, "movement"),  # Left-Top Accel/IMU (enclosed)
    (-94.0, -28.0, -32.0, "knob"),      # Left-Bottom Knob (EXPOSED)
    ( 88.0,  34.0,   0.0, "buzzer"),    # Right-Top Buzzer (sound grille)
    ( 92.0, -22.0,  24.0, "buttons"),   # Right-Bottom Buttons A/B/C (EXPOSED)
]

# 8 Perimeter M3 clamshell screw locations
RIM_SCREWS = [
    (-124.0,  52.0), (124.0,  52.0),
    (-124.0, -52.0), (124.0, -52.0),
    ( -48.0,  58.0), ( 48.0,  58.0),
    ( -48.0, -58.0), ( 48.0, -58.0),
]


def make_yoke_sketch(inset: float = 0.0):
    """Sculpted F1-yoke silhouette matching the user's notched cardboard wheel."""
    w = WHEEL_W - 2 * inset
    h = WHEEL_H - 2 * inset
    with BuildSketch() as sk:
        RectangleRounded(w, h, radius=max(8.0, 18.0 - inset))
        # Top & bottom waist notches matching the photo
        with Locations((0, h / 2 - 3.5)):
            RectangleRounded(84.0 + inset, 16.0, radius=5.5, mode=Mode.SUBTRACT)
        with Locations((0, -h / 2 + 3.5)):
            RectangleRounded(84.0 + inset, 16.0, radius=5.5, mode=Mode.SUBTRACT)
        # Ergonomic grip indentations on left & right outer edges
        with Locations((-w / 2 - 3.5, 0)):
            Circle(radius=15.0, mode=Mode.SUBTRACT)
        with Locations((w / 2 + 3.5, 0)):
            Circle(radius=15.0, mode=Mode.SUBTRACT)
    return sk.sketch


# ==============================================================================
# PART 1: MAIN BASE SHELL (UNO Q + 5 Modulinos + Cable Pass-Through + Vents)
# ==============================================================================
with BuildPart() as base_bp:
    # 1. Outer body
    with BuildSketch(Plane.XY):
        add(make_yoke_sketch(0.0))
    extrude(amount=BASE_H)

    # 2. Hollow electronics cavity
    with BuildSketch(Plane.XY.offset(FLOOR_T)):
        add(make_yoke_sketch(WALL_T))
    extrude(amount=CAVITY_H + 1.0, mode=Mode.SUBTRACT)

    # 3. 8 Perimeter M3 screw bosses
    with Locations([(x, y, FLOOR_T) for x, y in RIM_SCREWS]):
        Cylinder(radius=3.5, height=CAVITY_H, align=(Align.CENTER, Align.CENTER, Align.MIN))
    with Locations([(x, y, FLOOR_T + 2.0) for x, y in RIM_SCREWS]):
        Cylinder(radius=BOSS_ID / 2, height=CAVITY_H, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)

    # 4. Arduino UNO Q 4x M3 standoffs
    uno_boss_pts = [(UNO_X + hx, UNO_Y + hy, FLOOR_T) for hx, hy in UNO_HOLES]
    with Locations(uno_boss_pts):
        Cylinder(radius=BOSS_OD / 2, height=STANDOFF_H, align=(Align.CENTER, Align.CENTER, Align.MIN))
        Cylinder(radius=BOSS_ID / 2, height=STANDOFF_H + 0.5, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)

    # 5. All 5 Modulino 4x M3 standoffs (20 bosses total)
    for mx, my, ang, _name in MODULINOS:
        with Locations(Pos(mx, my, FLOOR_T) * Rot(0, 0, ang)):
            with Locations([(-MOD_HX, -MOD_HY), (MOD_HX, -MOD_HY), (-MOD_HX, MOD_HY), (MOD_HX, MOD_HY)]):
                Cylinder(radius=BOSS_OD / 2 - 0.2, height=STANDOFF_H, align=(Align.CENTER, Align.CENTER, Align.MIN))
                Cylinder(radius=BOSS_ID / 2, height=STANDOFF_H + 0.5, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)

    # 6. Rear USB-C cable pass-through hole to the LEFT of UNO Q (exact match to photo!)
    with Locations((UNO_X - UNO_W / 2 - 14.0, UNO_Y + 6.0, -0.5)):
        Box(16.0, 14.0, FLOOR_T + 1.5, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)

    # 7. QRB2210 cooling vent slots underneath UNO Q
    with Locations([(UNO_X + i * 7.5, UNO_Y, -0.5) for i in range(-3, 4)]):
        Box(3.2, 26.0, FLOOR_T + 1.5, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)

    # 8. Rear velcro / power-bank strap pass-through slots
    with Locations([(-46.0, -24.0, -0.5), (46.0, -24.0, -0.5)]):
        Box(4.0, 24.0, FLOOR_T + 1.5, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)

    # Smooth bottom outer perimeter chamfer
    bottom_face = base_bp.faces().sort_by(Axis.Z)[0]
    chamfer(bottom_face.outer_wire().edges(), length=0.8)

base_shell = base_bp.part
base_shell.label = "Base_Shell"
base_shell.color = Color(0.13, 0.15, 0.21)  # Matte carbon dark gray


# ==============================================================================
# PART 2: FRONT FACEPLATE (Exposes Pixels, Knob, Buttons A/B/C & 8x13 LED Matrix)
# ==============================================================================
with BuildPart() as lid_bp:
    # 1. Main faceplate sitting cleanly on BASE_H
    with BuildSketch(Plane.XY.offset(BASE_H)):
        add(make_yoke_sketch(0.0))
    extrude(amount=LID_T)

    # 2. Snap-fit inner alignment lip (notched clear of the 8 rim screw bosses)
    with BuildSketch(Plane.XY.offset(BASE_H - 2.0)):
        add(make_yoke_sketch(WALL_T + LID_CLEARANCE))
        add(make_yoke_sketch(WALL_T + LID_CLEARANCE + 1.8), mode=Mode.SUBTRACT)
        with Locations(RIM_SCREWS):
            Circle(radius=4.1, mode=Mode.SUBTRACT)
    extrude(amount=2.0)

    # 3. 8x M3 countersunk perimeter screw holes
    with Locations([(x, y, BASE_H - 3.0) for x, y in RIM_SCREWS]):
        Cylinder(radius=1.7, height=LID_T + 4.0, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
    with Locations([(x, y, BASE_H + LID_T - 1.4) for x, y in RIM_SCREWS]):
        Cylinder(radius=3.1, height=2.0, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)

    # 4. EXPOSED: Arduino UNO Q 8x13 LED Matrix Window (lower-right quadrant of UNO Q!)
    with BuildSketch(Plane.XY.offset(BASE_H - 1.0)):
        with Locations((UNO_X + 11.0, UNO_Y - 11.0)):
            RectangleRounded(32.0, 20.0, radius=2.5)
    extrude(amount=LID_T + 2.5, mode=Mode.SUBTRACT)

    # 5. EXPOSED: Modulino Pixels 8-LED Shift Bar Window (Center-Top)
    with BuildSketch(Plane.XY.offset(BASE_H - 1.0)):
        with Locations((0.0, 46.0)):
            RectangleRounded(36.0, 9.0, radius=2.0)
    extrude(amount=LID_T + 2.5, mode=Mode.SUBTRACT)

    # 6. EXPOSED: Modulino Knob Ø19 mm Cutout (Left-Bottom, -32 deg)
    with Locations(Pos(-94.0, -28.0, BASE_H - 1.0) * Rot(0, 0, -32.0)):
        Cylinder(radius=9.5, height=LID_T + 2.5, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)

    # 7. EXPOSED: Modulino Buttons A / B / C + LEDs Window (Right-Bottom, +24 deg)
    with BuildSketch(Plane.XY.offset(BASE_H - 1.0)):
        with Locations(Pos(92.0, -22.0) * Rot(0, 0, 24.0)):
            RectangleRounded(34.0, 15.0, radius=3.5)
    extrude(amount=LID_T + 2.5, mode=Mode.SUBTRACT)

    # 8. PROTECTED + ACOUSTIC GRILLE: Modulino Buzzer (Right-Top, 0 deg)
    with Locations(Pos(88.0, 34.0, BASE_H - 1.0)):
        with Locations([(-6.0, 0.0), (0.0, 0.0), (6.0, 0.0), (0.0, 6.0), (0.0, -6.0)]):
            Cylinder(radius=2.0, height=LID_T + 2.5, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)

    # 9. PROTECTED: Modulino Movement/Accel (Left-Top, 0 deg) — fully enclosed!

    # Smooth top outer perimeter chamfer
    top_face = lid_bp.faces().sort_by(Axis.Z)[-1]
    chamfer(top_face.outer_wire().edges(), length=0.8)

front_lid = lid_bp.part
front_lid.label = "Front_Faceplate"
front_lid.color = Color(0.06, 0.65, 0.78)  # Arduino cyan accent faceplate


result = Compound(label="TurboQ_Steering_Wheel_Enclosure", children=[base_shell, front_lid])
