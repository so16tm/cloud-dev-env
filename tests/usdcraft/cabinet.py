"""CI 用: スキル (usdcraft_kit・build.py) の確認。塗装 (clearcoat)・ガラス (transmission) の扉と飾りのボルトを持つ棚"""

import math

from sdk import (
    ArticulatedObject,
    ArticulationType,
    BaseMode,
    Box,
    Cylinder,
    Inertial,
    MotionLimits,
    MotionProperties,
    Origin,
    PhysxJointFriction,
    RigidBodyProperties,
    TestContext,
    TestReport,
)
from usdcraft_kit import game_mesh, rounded_tray

BODY = (0.40, 0.30, 0.50)
DOOR = Box((0.38, 0.012, 0.46))
DOOR_ORIGIN = Origin(xyz=(0.19, -0.006, 0.0))


def build_object_model() -> ArticulatedObject:
    model = ArticulatedObject(name="glass_cabinet", base_mode=BaseMode.FLOATING)
    paint = model.material("red_paint", rgba=(0.7, 0.1, 0.1, 1.0), roughness=0.4, clearcoat=0.8, clearcoat_roughness=0.1)
    glass = model.material("glass", rgba=(0.9, 0.95, 1.0, 1.0), roughness=0.05, transmission=0.9, ior=1.5)
    steel = model.material("steel", rgba=(0.6, 0.6, 0.62, 1.0), metallic=1.0, roughness=0.3)
    model.physics_material("wood_contact", static_friction=0.5, dynamic_friction=0.4, restitution=0.05, density=600.0)

    body = model.part(
        "body",
        inertial=Inertial.from_geometry(Box(BODY), mass=6.0, origin=Origin(xyz=(0.0, 0.0, BODY[2] / 2))),
        rigid_body=RigidBodyProperties(physics_material="wood_contact"),
    )
    # 開口を -Y に向けるため、上の開いた箱を X 軸まわりに倒す
    # 口の縁に扉が当たる平らな面を残すため、丸めの半径は壁の厚みより小さくする
    tray = rounded_tray(BODY[0], BODY[2], BODY[1], wall=0.015, radius=0.01)
    body.visual(
        game_mesh(tray, "body_shell", assets=body.assets),
        origin=Origin(xyz=(0.0, BODY[1] / 2, BODY[2] / 2), rpy=(math.pi / 2, 0.0, 0.0)),
        material=paint,
        name="shell",
    )
    for i, x in enumerate((-0.17, 0.17)):
        body.visual(
            Cylinder(radius=0.006, length=0.006),
            origin=Origin(xyz=(x, -BODY[1] / 2 + 0.003, 0.02), rpy=(math.pi / 2, 0.0, 0.0)),
            material=steel,
            name=f"bolt_{i}",
            collidable=False,
        )

    door = model.part(
        "door",
        inertial=Inertial.from_geometry(DOOR, mass=1.5, origin=DOOR_ORIGIN),
        rigid_body=RigidBodyProperties(physics_material="wood_contact"),
    )
    door.visual(DOOR, origin=DOOR_ORIGIN, material=glass, name="pane")
    model.articulation(
        "body_to_door",
        ArticulationType.REVOLUTE,
        parent=body,
        child=door,
        origin=Origin(xyz=(-0.19, -BODY[1] / 2, BODY[2] / 2)),
        # 手前 (-Y) へ開く向き
        axis=(0.0, 0.0, -1.0),
        motion_limits=MotionLimits(lower=0.0, upper=math.radians(100.0), effort=5.0, velocity=2.0),
        motion_properties=MotionProperties(damping=0.2, friction=0.05),
        physx_joint_resistance=PhysxJointFriction.from_breakaway_effort(0.2, dynamic_ratio=0.75),
    )
    return model


def run_tests() -> TestReport:
    ctx = TestContext(object_model)
    ctx.check("door_joint", len(object_model.articulations) == 1, "扉の関節が1つ")
    return ctx.report()


object_model = build_object_model()
