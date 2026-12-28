"""The artwork of DexMentor, drawn with Blender (Cycles) on GitHub's machines: .github/workflows/artwork.yml.
usage: python scene.py SHOT OUT.png [preview]    SHOT = home-dark-off | home-dark-on | home-light-off | home-light-on | line-off | line-on
Off and on are the same picture without and with liquid in the glass line, so the page can let it run through."""
import json, math, sys
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector as V
shot, out = sys.argv[1], sys.argv[2]
preview = len(sys.argv) > 3
kind = shot.split("-")[0]; on = shot.endswith("-on"); dark = "light" not in shot
bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene


def lin(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c] + [1]


def mat(name, color, metal=0.0, rough=.4, glass=0.0, glow=0.0, coat=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = lin(color); b.inputs["Metallic"].default_value = metal; b.inputs["Roughness"].default_value = rough
    b.inputs["Transmission Weight"].default_value = glass; b.inputs["IOR"].default_value = 1.2 if glass else 1.5; b.inputs["Coat Weight"].default_value = coat
    if glow: b.inputs["Emission Color"].default_value = lin(color); b.inputs["Emission Strength"].default_value = glow
    return m


TEAL = mat("teal", "#1f7d8a", .15, .32, coat=.6); DEEP = mat("deep", "#12474f", .2, .35, coat=.5)
STEEL = mat("steel", "#b9c4c6", 1, .28); IRON = mat("iron", "#59676b", 1, .42); BOLT = mat("bolt", "#d8dfe0", 1, .22)
AMBER = mat("amber", "#f39a24", .1, .3, coat=.8); LIQ = mat("liquid", "#ff7a00", 0, .25, glow=1.15 if dark else .55)
GLASS = mat("glass", "#dff6f8", 0, .03, glass=1); CLAD = mat("clad", "#dfe7e8", .9, .36); PAPER = mat("paper", "#f4f7f5", 0, .7)
INK = mat("ink", "#5b7d83", 0, .8); MARK = mat("mark", "#ffb545", 0, .5, glow=1.8 if on else 0); CONC = mat("conc", "#6d8286" if dark else "#a9bcbf", 0, .85)


def give(m, smooth=True):
    o = bpy.context.object; o.data.materials.append(m)
    if smooth:
        for p in o.data.polygons: p.use_smooth = len(p.vertices) == 4
    return o


def rod(a, b, r, m, n=48):
    a, b = V(a), V(b); d = b - a
    bpy.ops.mesh.primitive_cylinder_add(vertices=n, radius=r, depth=d.length, location=(a + b) / 2, rotation=d.to_track_quat("Z", "Y").to_euler())
    o = give(m, n > 8)
    if r > .03:
        bv = o.modifiers.new("b", "BEVEL"); bv.width = min(.025, r * .2); bv.segments = 2; bv.limit_method = "ANGLE"
    return o


def ring(c, axis, R, r, m):
    bpy.ops.mesh.primitive_torus_add(location=c, rotation=V(axis).to_track_quat("Z", "Y").to_euler(), major_radius=R, minor_radius=r, major_segments=64, minor_segments=16)
    return give(m)


def box(c, size, m, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=c, rotation=rot); o = bpy.context.object; o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bv = o.modifiers.new("b", "BEVEL"); bv.width = min(.02, min(size) * .3); bv.segments = 2; o.data.materials.append(m); return o


def route(pts, R):
    """The points of a run with every corner turned into an elbow of radius R."""
    pts = [V(p) for p in pts]; res = [pts[0]]
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        u, w = (a - b).normalized(), (c - b).normalized(); centre = b + (u + w) * R
        for i in range(17):
            t = i / 16 * math.pi / 2; res.append(centre - w * R * math.cos(t) - u * R * math.sin(t))
    return res + [pts[-1]]


def pipe(pts, r, m, R=None):
    line = route(pts, R or r * 2.1) if len(pts) > 2 else [V(p) for p in pts]
    c = bpy.data.curves.new("p", "CURVE"); c.dimensions = "3D"; c.bevel_depth = r; c.bevel_resolution = 14; c.use_fill_caps = True
    s = c.splines.new("POLY"); s.points.add(len(line) - 1)
    for p, q in zip(s.points, line): p.co = (*q, 1)
    s.use_smooth = True; o = bpy.data.objects.new("p", c); S.collection.objects.link(o); c.materials.append(m); return line


def flange(p, d, r, m=STEEL):
    p, d = V(p), V(d).normalized(); side = d.orthogonal().normalized(); t = r * .2
    for s in (-1, 1): rod(p + d * s * .012, p + d * s * (t + .012), r * 1.62, m, 64)
    for i in range(8):
        a = i * math.pi / 4 + .39; q = p + (side * math.cos(a) + d.cross(side) * math.sin(a)) * r * 1.32
        rod(q - d * t * 1.9, q + d * t * 1.9, r * .115, BOLT, 6)


def valve(p, d, up, r, k=1.0):
    p, d, up = V(p), V(d).normalized(), V(up).normalized()
    for s in (-1, 1): flange(p + d * s * r * 1.75, d, r)
    rod(p - d * r * 1.7, p + d * r * 1.7, r * 1.12, DEEP)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=r * 1.38, location=p); give(DEEP)
    rod(p, p + up * r * 2.1 * k, r * .72, DEEP); rod(p + up * r * 1.75 * k, p + up * r * 2.12 * k, r * 1.08, STEEL)
    rod(p + up * r * 2 * k, p + up * r * 3.9 * k, r * .16, BOLT, 24); w = p + up * r * 3.55 * k; ring(w, up, r * 1.3, r * .15, AMBER)
    a = up.orthogonal().normalized(); b = up.cross(a); rod(w - up * r * .14, w + up * r * .14, r * .3, AMBER)
    for e in (a, b): rod(w - e * r * 1.3, w + e * r * 1.3, r * .1, AMBER, 16)


def glassline(pts, r, R=None):
    line = pipe(pts, r, GLASS, R)
    if on: pipe(pts, r * .8, LIQ, R)
    return line


def light(kind_, loc, energy, color, size=6, target=(0, 0, 1)):
    d = bpy.data.lights.new("l", kind_); d.energy = energy; d.color = lin(color)[:3]
    if kind_ == "AREA": d.size = size
    else: d.angle = .12
    o = bpy.data.objects.new("l", d); S.collection.objects.link(o); o.location = loc
    o.rotation_euler = (V(target) - V(loc)).to_track_quat("-Z", "Y").to_euler()


cam = bpy.data.cameras.new("c"); cam.type = "ORTHO"; C = bpy.data.objects.new("c", cam); S.collection.objects.link(C); S.camera = C
S.world = bpy.data.worlds.new("w"); S.world.use_nodes = True; bg = S.world.node_tree.nodes["Background"]

if kind == "home":
    r = .36
    path = [(-6.5, -6.5, 1.1), (-6.5, -1, 1.1), (-2.2, -1, 1.1), (-2.2, -1, 4.6), (-2.2, 4.4, 4.6), (3.2, 4.4, 4.6), (3.2, 4.4, 1.5), (5.4, 4.4, 1.5)]
    line = glassline(path, r, .85)
    for p, d in [((-6.5, -5.2, 1.1), (0, 1, 0)), ((-6.5, -2.1, 1.1), (0, 1, 0)), ((-5.3, -1, 1.1), (1, 0, 0)), ((-2.2, -1, 2.2), (0, 0, 1)), ((-2.2, -1, 3.5), (0, 0, 1)),
                 ((-2.2, .2, 4.6), (0, 1, 0)), ((-2.2, 3.2, 4.6), (0, 1, 0)), ((-1, 4.4, 4.6), (1, 0, 0)), ((3.2, 4.4, 3.2), (0, 0, 1)), ((4.7, 4.4, 1.5), (1, 0, 0))]: flange(p, d, r)
    valve((-3.95, -1, 1.1), (1, 0, 0), (0, 0, 1), r); valve((1, 4.4, 4.6), (1, 0, 0), (0, 0, 1), r)
    # a column with heads, skirt, bands and nozzles, inside the loop of the line
    x, y = .9, .9; rod((x, y, 0), (x, y, .5), 1.18, CONC, 96); rod((x, y, .45), (x, y, 1.1), 1.02, DEEP, 96); rod((x, y, 1.1), (x, y, 4.9), 1.3, TEAL, 128)
    for z, s in ((1.1, .5), (4.9, .62)):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=1.3, location=(x, y, z)); give(TEAL).scale.z = s
    for z in (1.5, 4.5): ring((x, y, z), (0, 0, 1), 1.3, .055, STEEL)
    rod((x, y, 5.6), (x, y, 6.15), .26, TEAL); flange((x, y, 6.15), (0, 0, 1), .26)
    rod((x, y, 3.3), (x, y - 1.75, 3.3), .42, TEAL); flange((x, y - 1.75, 3.3), (0, 1, 0), .42); rod((x, y - 1.85, 3.3), (x, y - 1.98, 3.3), .5, STEEL)
    pipe([(x + 1, y, 2.1), (x + 2.5, y, 2.1), (x + 2.5, y, .62), (x + 2.5, y - 8, .62)], .24, STEEL); flange((x + 1.75, y, 2.1), (1, 0, 0), .24)
    valve((x + 2.5, y - 3.2, .62), (0, 1, 0), (0, 0, 1), .24)
    # a rack of lines running out to the lower right
    for dx, rr, m in ((4.35, .3, TEAL), (5.2, .2, IRON), (5.95, .34, CLAD)):
        pipe([(dx, -7.4, .62), (dx, 1.2, .62), (dx + 3.4, 1.2, .62)] if m is CLAD else [(dx, -7.4, .62), (dx, 2.6, .62)], rr, m)
        for yy in range(-6, 1, 2):
            if m is CLAD: ring((dx, yy + .5, .62), (0, 1, 0), rr, .022, STEEL)
            elif yy in (-4, 0): flange((dx, yy + 1.1, .62), (0, 1, 0), rr)
    for yy in (-6.2, -2.6, .6): box((4.7, yy, .12), (3.9, .34, .24), CONC)
    # supports under the high run
    for px, py, h in ((-2.2, 2, 4.2), (2.3, 4.4, 4.2)):
        box((px, py, h / 2), (.16, .3, h), IRON); box((px, py, .06), (.7, .7, .12), CONC); box((px, py, h), (.6, .6, .08), IRON)
    for px, py in ((-6.5, -4), (-6.5, -6)): box((px, py, .36), (.3, .3, .72), CONC)
    # the page the line leads to: a drawing on a stand, facing the reader, with the row that answers lit
    n = V((1, -1, .32)).normalized(); rx = V((1, 1, 0)).normalized(); uy = n.cross(rx); c0 = V((6.9, 3.6, 2.9)); rot = (math.radians(90 - 12.7), 0, math.radians(45))
    def at(u, v, w=0.0): return c0 + rx * u + uy * v + n * w
    box(at(0, 0), (3.5, 4.5, .1), IRON, rot); box(at(0, 0, .07), (3.3, 4.3, .04), PAPER, rot)
    for v, w in ((1.75, 1.7), (1.4, 2.7), (1.1, 2.7), (.8, 2.2)): box(at(-1.4 + w / 2, v, .1), (w, .09, .02), INK, rot)
    for i in range(6): box(at(0, .4 - i * .38, .1), (2.8, .025, .02), INK, rot)
    for u in (-1.4, -.45, .5, 1.4): box(at(u, -.55, .1), (.025, 1.9, .02), INK, rot)
    box(at(0, -.55, .1), (2.8, .36, .03), MARK, rot)
    for u in (-1.1, .2, 1.1): box(at(u, -1.98, .1), (.5, .1, .02), INK, rot)
    for s in (-1.2, 1.2):
        foot = at(s, -2.1, -.1); rod(foot, (foot.x, foot.y, 0), .07, IRON, 24)
    cam.ortho_scale = 20.5; S.render.resolution_x, S.render.resolution_y = 1720, 1180
    C.location = V((.25, .25, 2.6)) + V((1, -1, .8165)) * 24; C.rotation_euler = V((-1, 1, -.8165)).to_track_quat("-Z", "Y").to_euler()
    if dark:
        bg.inputs[0].default_value = lin("#2a6f7c"); bg.inputs[1].default_value = .42
        light("AREA", (-7, -9, 11), 1500, "#ffe2bd", 5); light("AREA", (10, 9, 9), 1500, "#58d5e6", 7); light("AREA", (9, -10, 5), 260, "#bfeaf0", 8)
    else:
        bg.inputs[0].default_value = lin("#dff1f4"); bg.inputs[1].default_value = .85
        light("SUN", (-6, -10, 13), 3.2, "#fff1dc"); light("AREA", (10, 9, 9), 500, "#bfeff6", 8)
    bpy.ops.mesh.primitive_plane_add(size=80); bpy.context.object.is_shadow_catcher = True
    bpy.context.view_layer.update(); q = [world_to_camera_view(S, C, p) for p in line]
    json.dump([[round(p.x * 1720, 1), round((1 - p.y) * 1180, 1)] for p in q], open(out.replace(".png", ".json"), "w"))
else:  # the progress line: a straight glass run with a valve after each step
    L, r = 36, .62
    def X(f): return (f - .5) * L
    glassline([(X(-.02), 0, 0), (X(1.02), 0, 0)], r)
    for f in (.17, .36, .80): valve((X(f), 0, 0), (1, 0, 0), (0, -.35, 1), r * .92, .8)
    for f in (.012, .58, .988): flange((X(f), 0, 0), (1, 0, 0), r * .95)
    cam.ortho_scale = L; S.render.resolution_x, S.render.resolution_y = 1800, 230
    C.location = (0, -30, 8.6); C.rotation_euler = (V((0, 0, .75)) - C.location).to_track_quat("-Z", "Y").to_euler()
    bg.inputs[0].default_value = lin("#8fc4cc"); bg.inputs[1].default_value = .6
    light("AREA", (-9, -9, 12), 2600, "#fff0da", 9); light("AREA", (12, 6, 9), 1800, "#7fe0ee", 9)

R = S.render; R.engine = "CYCLES"; R.film_transparent = True; S.cycles.film_transparent_glass = True; S.cycles.film_transparent_roughness = .1
S.cycles.device = "CPU"; S.cycles.samples = 24 if preview else 96; S.cycles.use_adaptive_sampling = True; S.cycles.adaptive_threshold = .03; S.cycles.use_denoising = True; S.cycles.max_bounces = 7; S.cycles.transmission_bounces = 6; S.cycles.use_persistent_data = False
S.view_settings.view_transform = "AgX"; S.view_settings.look = "AgX - Punchy"
R.image_settings.file_format = "PNG"; R.image_settings.color_mode = "RGBA"; R.filepath = out; R.resolution_percentage = 100
bpy.ops.render.render(write_still=True)
