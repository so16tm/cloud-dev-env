"""USDCraft の model.py から使う補助。cloud-prepare usdcraft が venv に .pth を置くので import usdcraft_kit で使える。"""

import cadquery as cq
from OCP.BRepTools import BRepTools
from sdk import mesh_from_cadquery

# mesh_from_cadquery の分割の細かさ (tolerance は m、angular は rad)。全辺を半径 0.01 で丸めた 0.4×0.2×0.1 m の箱での三角形の数:
#   fine 9,452 (SDK の既定)、game 1,756、coarse 476 (丸みは1分割。ほぼ面取り)
QUALITY = {
    "fine": {"tolerance": 0.001, "angular_tolerance": 0.1},
    "game": {"tolerance": 0.005, "angular_tolerance": 0.5},
    "coarse": {"tolerance": 0.02, "angular_tolerance": 1.0},
}


def checked(shape, what="shape"):
    """OCC は例外を出さずに不正な形を返すことがあるため、作った形はここで確かめて止める。"""
    for solid in shape.vals() if isinstance(shape, cq.Workplane) else [shape]:
        if hasattr(solid, "isValid") and not solid.isValid():
            raise ValueError(f"{what}: 不正な形になった。丸めの半径・肉厚・切り抜きの寸法を見直す")
    return shape


def rounded_tray(length, width, height, *, wall, radius):
    """上の開いた箱 (底面が z=0、中心が原点)。外形は全部の辺を radius で丸め、内形は上の辺以外を radius - wall で丸めて引く。

    丸めた箱を shell() でくり抜くと、wall < radius のとき無警告で壊れることがあるため使わない。底の厚みも wall。
    """
    if not 0 < wall < min(length, width) / 2 or wall >= height:
        raise ValueError(f"rounded_tray: 壁の厚み {wall} が大きすぎる")
    outer = cq.Workplane("XY").box(length, width, height, centered=(True, True, False))
    if radius > 0:
        outer = checked(outer.edges().fillet(radius), f"rounded_tray 外形 r={radius}")
    inner = (
        cq.Workplane("XY")
        .workplane(offset=wall)
        .box(length - 2 * wall, width - 2 * wall, height, centered=(True, True, False))
    )
    if radius - wall > 1e-4:
        inner = checked(inner.edges("not >Z").fillet(radius - wall), f"rounded_tray 内形 r={radius - wall}")
    return checked(outer.cut(inner), "rounded_tray")


def game_mesh(shape, name, *, assets=None, quality="game", **kwargs):
    """形を確かめてから、ゲーム向けの細かさでメッシュにする (mesh_from_cadquery と同じ引数)。"""
    # OCC は形に残った分割を使い回し、細かさの指定が効かなくなるため消しておく
    checked(shape, name)
    for solid in shape.vals() if isinstance(shape, cq.Workplane) else [shape]:
        if hasattr(solid, "wrapped"):
            BRepTools.Clean_s(solid.wrapped)
    return mesh_from_cadquery(shape, name, assets=assets, **{**QUALITY[quality], **kwargs})
