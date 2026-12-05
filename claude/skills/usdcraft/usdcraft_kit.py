"""USDCraft の model.py から使う補助。cloud-prepare usdcraft が venv に .pth を置くので import usdcraft_kit で使える。"""

import cadquery as cq
from OCP.BRepTools import BRepTools
from sdk import mesh_from_cadquery

# mesh_from_cadquery の分割の細かさ。SDK の既定 (fine) はゲームには三角形が多すぎる (丸めた箱で約1/3になる)
QUALITY = {
    "game": {"tolerance": 0.003, "angular_tolerance": 0.4},
    "fine": {"tolerance": 0.001, "angular_tolerance": 0.1},
}


def checked(shape, what="shape"):
    """OCC は例外を出さずに不正な形を返すことがあるため、作った形はここで確かめて止める。"""
    for solid in shape.vals() if isinstance(shape, cq.Workplane) else [shape]:
        if hasattr(solid, "isValid") and not solid.isValid():
            raise ValueError(f"{what}: 不正な形になった。丸めの半径・肉厚・切り抜きの寸法を見直す")
    return shape


def rounded_tray(length, width, height, *, wall, radius, floor=None):
    """縦の角を丸めた上の開いた箱 (底面が z=0、中心が原点)。

    丸めた箱を shell() でくり抜くと無警告で壊れることがあるため、外形から内形を引いて作る。
    """
    floor = wall if floor is None else floor
    if not 0 < wall < min(length, width) / 2 or not 0 < floor < height or not 0 < radius < min(length, width) / 2:
        raise ValueError("rounded_tray: wall・floor・radius が寸法に収まらない")
    outer = cq.Workplane("XY").box(length, width, height, centered=(True, True, False)).edges("|Z").fillet(radius)
    inner = (
        cq.Workplane("XY")
        .workplane(offset=floor)
        .box(length - 2 * wall, width - 2 * wall, height, centered=(True, True, False))
    )
    if radius > wall:
        inner = inner.edges("|Z").fillet(radius - wall)
    return checked(outer.cut(inner), "rounded_tray")


def game_mesh(shape, name, *, assets=None, quality="game", **kwargs):
    """形を確かめてから、ゲーム向けの細かさでメッシュにする (mesh_from_cadquery と同じ引数)。"""
    # OCC は形に残った分割を使い回し、細かさの指定が効かなくなるため消しておく
    checked(shape, name)
    for solid in shape.vals() if isinstance(shape, cq.Workplane) else [shape]:
        if hasattr(solid, "wrapped"):
            BRepTools.Clean_s(solid.wrapped)
    return mesh_from_cadquery(shape, name, assets=assets, **{**QUALITY[quality], **kwargs})
