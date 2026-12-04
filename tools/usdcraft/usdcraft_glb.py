"""USDCraft の model.py を Godot で読み込める .glb にする。

1. /opt/usdcraft/sdk/_docs/common/00_quickstart.md を読む。必要に応じて同じ _docs/ と、似た例を _examples/ から読む
2. model.py を書く (ひな形は /opt/usdcraft/scaffold.py)。usdcraft check <model.py の絶対パス> で検査できる
3. usdcraft-glb model.py -o door.glb

部品の親子関係を保つ。可動部品はノードの原点が回転・移動の軸の位置になり、Godot では get_meta("extras") で
joint・type (revolute / prismatic)・axis (ノードのローカル軸)・lower / upper (rad または m。無制限なら無い) を読める。
布・柔らかい物・液体は初期形状のメッシュだけを出す (シミュレーションの設定は Godot に移せない)。
"""

import argparse
import itertools
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image
from pxr import Gf, Usd, UsdGeom, UsdPhysics, UsdShade
from trimesh.visual import TextureVisuals
from trimesh.visual.material import PBRMaterial

Z_UP_TO_Y_UP = trimesh.transformations.rotation_matrix(-np.pi / 2, (1, 0, 0))


def warn(message):
    print(f"warning: {message}", file=sys.stderr)


def world_matrix(prim, cache):
    # USD は行ベクトル、trimesh は列ベクトル
    return np.array(cache.GetLocalToWorldTransform(prim)).T


def texture_image(connected):
    path = connected.GetInput("file").Get()
    return Image.open(path.resolvedPath or path.path)


def to_material(material):
    if not material:
        return PBRMaterial(baseColorFactor=[0.8, 0.8, 0.8, 1.0], metallicFactor=0.0, roughnessFactor=0.8)
    shader = material.ComputeSurfaceSource()[0]
    values, textures = {}, {}
    for shader_input in shader.GetInputs():
        sources = shader_input.GetConnectedSources()[0]
        if sources:
            textures[shader_input.GetBaseName()] = UsdShade.Shader(sources[0].source.GetPrim())
        else:
            values[shader_input.GetBaseName()] = shader_input.Get()
    color = (1.0, 1.0, 1.0) if "diffuseColor" in textures else values.get("diffuseColor", (0.8, 0.8, 0.8))
    opacity = values.get("opacity", 1.0)
    result = PBRMaterial(
        name=material.GetPrim().GetName(),
        baseColorFactor=[*color, opacity],
        metallicFactor=values.get("metallic", 0.0),
        roughnessFactor=values.get("roughness", 0.5),
        emissiveFactor=values.get("emissiveColor"),
        alphaMode="BLEND" if opacity < 1.0 else None,
        doubleSided=True,
    )
    for name, shader in textures.items():
        if name == "diffuseColor":
            result.baseColorTexture = texture_image(shader)
        elif name == "normal":
            result.normalTexture = texture_image(shader)
        elif name == "opacity":
            result.alphaMode = "MASK" if "opacityThreshold" in values else "BLEND"
        else:
            warn(f"{result.name}: {name} のテクスチャは移していない")
    return result


def per_corner(values, interpolation, point_index, face_index):
    """面の角ごとの値に揃える"""
    values = np.asarray(values)
    if interpolation in (UsdGeom.Tokens.vertex, UsdGeom.Tokens.varying):
        return values[point_index]
    if interpolation == UsdGeom.Tokens.uniform:
        return values[face_index]
    if interpolation == UsdGeom.Tokens.constant:
        return np.repeat(values[:1], len(point_index), axis=0)
    return values


def to_trimeshes(prim):
    """マテリアルごとに分けたメッシュを返す"""
    mesh = UsdGeom.Mesh(prim)
    counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get())
    point_index = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
    face_index = np.repeat(np.arange(len(counts)), counts)
    corners = [np.asarray(mesh.GetPointsAttr().Get(), dtype=np.float64)[point_index]]
    normals = mesh.GetNormalsAttr().Get()
    if normals:
        corners.append(per_corner(normals, mesh.GetNormalsInterpolation(), point_index, face_index))
    st = UsdGeom.PrimvarsAPI(prim).GetPrimvar("st")
    if st and st.HasValue():
        corners.append(per_corner(st.ComputeFlattened(), st.GetInterpolation(), point_index, face_index))
    corners = np.hstack(corners)

    # 多角形は扇形に三角形へ分ける
    start = np.cumsum(counts) - counts
    triangles = np.array([(s, s + i, s + i + 1) for s, n in zip(start, counts) for i in range(1, n - 1)])
    triangle_face = np.repeat(np.arange(len(counts)), np.maximum(counts - 2, 0))

    material = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()[0]
    groups, rest = [], np.ones(len(counts), dtype=bool)
    for subset in UsdShade.MaterialBindingAPI(prim).GetMaterialBindSubsets():
        faces = np.asarray(subset.GetIndicesAttr().Get())
        groups.append((UsdShade.MaterialBindingAPI(subset).ComputeBoundMaterial()[0], np.isin(triangle_face, faces)))
        rest[faces] = False
    groups.append((material, rest[triangle_face]))

    for material, mask in groups:
        if not mask.any():
            continue
        vertices, faces = np.unique(corners[triangles[mask]].reshape(-1, corners.shape[1]), axis=0, return_inverse=True)
        yield trimesh.Trimesh(
            vertices=vertices[:, :3],
            faces=faces.reshape(-1, 3),
            vertex_normals=vertices[:, 3:6] if normals else None,
            visual=TextureVisuals(uv=vertices[:, -2:] if st and st.HasValue() else None, material=to_material(material)),
            process=False,
        )


def read_joints(stage):
    """動く側の部品のパス -> (親の部品のパス, 部品から見た軸の位置と向き, extras)"""
    joints = {}
    for prim in stage.Traverse():
        if not prim.IsA(UsdPhysics.Joint):
            continue
        joint = UsdPhysics.Joint(prim)
        parent, child = joint.GetBody0Rel().GetTargets(), joint.GetBody1Rel().GetTargets()
        if not parent or not child:
            continue
        extras = {"joint": prim.GetName()}
        if prim.IsA(UsdPhysics.RevoluteJoint) or prim.IsA(UsdPhysics.PrismaticJoint):
            revolute = prim.IsA(UsdPhysics.RevoluteJoint)
            typed = UsdPhysics.RevoluteJoint(prim) if revolute else UsdPhysics.PrismaticJoint(prim)
            extras["type"] = "revolute" if revolute else "prismatic"
            extras["axis"] = [float(typed.GetAxisAttr().Get() == axis) for axis in "XYZ"]
            for name, attr in (("lower", typed.GetLowerLimitAttr()), ("upper", typed.GetUpperLimitAttr())):
                limit = attr.Get()
                if limit is not None and np.isfinite(limit):
                    extras[name] = float(np.radians(limit) if revolute else limit)
        rotation = Gf.Matrix4d().SetRotate(Gf.Quatd(joint.GetLocalRot1Attr().Get()))
        frame = np.array(rotation.SetTranslateOnly(Gf.Vec3d(joint.GetLocalPos1Attr().Get()))).T
        joints[child[0]] = (parent[0], frame, extras)
    return joints


def convert(usd_path, glb_path):
    stage = Usd.Stage.Open(str(usd_path))
    cache = UsdGeom.XformCache()
    joints = read_joints(stage)
    links = [p for p in stage.Traverse() if p.HasAPI(UsdPhysics.RigidBodyAPI)]
    # ノードの原点を軸の位置に合わせ、Godot でノードを回すだけで動くようにする
    frames = {
        p.GetPath(): world_matrix(p, cache) @ (joints[p.GetPath()][1] if p.GetPath() in joints else np.eye(4))
        for p in links
    }
    scene = trimesh.Scene()
    root = stage.GetDefaultPrim().GetName()
    scene.graph.update(frame_from=scene.graph.base_frame, frame_to=root, matrix=Z_UP_TO_Y_UP)
    for path, frame in frames.items():
        parent, _, extras = joints.get(path, (None, None, None))
        parent_frame = frames.get(parent, np.eye(4))
        scene.graph.update(
            frame_from=parent.name if parent in frames else root,
            frame_to=path.name,
            matrix=np.linalg.inv(parent_frame) @ frame,
            **({"metadata": extras} if extras else {}),
        )

    for prim in Usd.PrimRange.Stage(stage, Usd.TraverseInstanceProxies()):
        if not prim.IsA(UsdGeom.Gprim):
            continue
        image = UsdGeom.Imageable(prim)
        if image.ComputePurpose() not in (UsdGeom.Tokens.default_, UsdGeom.Tokens.render):
            continue
        if image.ComputeVisibility() == UsdGeom.Tokens.invisible:
            continue
        if not prim.IsA(UsdGeom.Mesh):
            warn(f"{prim.GetPath()}: {prim.GetTypeName()} は移していない")
            continue
        link = next((p for p in prim.GetPath().GetAncestorsRange() if p in frames), None)
        matrix = np.linalg.inv(frames.get(link, np.eye(4))) @ world_matrix(prim, cache)
        # .../Visuals/<名前>/... の <名前>。同じ名前のノードは上書きされるため、重なったら番号を付ける
        names = str(prim.GetPath()).split("/")
        label = names[names.index("Visuals") + 1] if "Visuals" in names else prim.GetName()
        for part in to_trimeshes(prim):
            base = f"{link.name if link else root}_{label}"
            name = next(n for i in itertools.count(1) if (n := base if i == 1 else f"{base}_{i}") not in scene.graph.nodes)
            scene.add_geometry(
                part, node_name=name, geom_name=name, parent_node_name=link.name if link else root, transform=matrix
            )
    if not scene.geometry:
        sys.exit("メッシュが1つも無い")
    Path(glb_path).parent.mkdir(parents=True, exist_ok=True)
    scene.export(str(glb_path), file_type="glb", include_normals=True)
    print(f"{glb_path}: 部品 {len(frames)}、メッシュ {len(scene.geometry)}、三角形 {sum(len(g.faces) for g in scene.geometry.values())}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model", type=Path, help="model.py (または usdcraft compile が出した .usdc)")
    parser.add_argument("-o", "--output", type=Path, required=True, help="出力する .glb")
    args = parser.parse_args()
    if args.model.suffix != ".py":
        convert(args.model, args.output)
        return
    with tempfile.TemporaryDirectory() as out:
        usdcraft = Path(sys.executable).with_name("usdcraft")
        command = [usdcraft, "compile", args.model.resolve(), "--output", out, "--no-render"]
        if code := subprocess.run(command).returncode:
            sys.exit(code)
        convert(Path(out, "isaac", "model.usdc"), args.output)


if __name__ == "__main__":
    main()
