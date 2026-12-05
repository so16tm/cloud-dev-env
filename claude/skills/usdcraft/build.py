"""USDCraft の model.py を検査し、USD と Godot 用の .glb にする。複数を1つのプロセスで続けて処理する。

使い方: /opt/usdcraft/.venv/bin/python ~/.claude/skills/usdcraft/build.py a.py b.py -o out
  out/<名前>/ に USD (usdcraft compile と同じ構成)、out/<名前>.glb を書く。1つが失敗しても残りは続ける

.glb の中身
- 部品の親子関係を保つ。可動部品はノードの原点が軸の位置になり、ノードの extras に
  joint・type (revolute / prismatic)・axis (ノードのローカル軸)・lower / upper (rad または m。無制限なら無い) を出す
- 材質は clearcoat・transmission・ior を glTF の拡張 (KHR_materials_*) と材質の extras の両方に出す。
  Godot はこれらの拡張を読まないため、usdcraft_import.gd を import script にして extras から当てる
- 布・柔らかい物・液体は初期形状のメッシュだけを出す
"""

import argparse
import itertools
import json
import struct
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image
from pxr import Gf, Tf, Usd, UsdGeom, UsdPhysics, UsdShade
from trimesh.visual import TextureVisuals
from trimesh.visual.material import PBRMaterial
from usdcraft.compile import compiler

Z_UP_TO_Y_UP = trimesh.transformations.rotation_matrix(-np.pi / 2, (1, 0, 0))


def warn(message):
    print(f"  warning: {message}")


def compile_model(model_path, usd_dir):
    """model.py の検査 (run_tests を含む) と USD の書き出しを、このプロセスの中で行う。

    usdcraft compile はモデルごとに別プロセスを起こして読み込みに時間がかかるため使わない。
    材質の元の値 (USD では transmission が不透明度に畳まれる) を読むため、実行したモデルの globals も返す。
    """
    captured = {}
    original = compiler.load_model_globals

    def capture(path):
        captured.update(original(path))
        return captured

    compiler.load_model_globals = capture
    usd_dir.mkdir(parents=True, exist_ok=True)
    try:
        report = compiler.compile_urdf_report(model_path, run_checks=True, usd_output_dir=usd_dir, usd_strict=True)
    finally:
        compiler.load_model_globals = original
    (usd_dir / "model.urdf").write_text(report.urdf_xml, encoding="utf-8")
    if report.warnings:
        # 1件が長いため、ここでは件数だけ出す
        (usd_dir / "warnings.txt").write_text("\n\n".join(map(str, report.warnings)), encoding="utf-8")
        warn(f"検査の警告 {len(report.warnings)} 件: {usd_dir / 'warnings.txt'}")
    return Path(report.artifacts["usdc"]), captured["object_model"]


def material_info(object_model):
    """USD の材質名 -> 元の材質。USD の名前は書き出し (_NameScope) と同じ規則で作る"""
    used, result = set(), {}
    for material in object_model.materials:
        valid = Tf.MakeValidIdentifier(str(material.name or "Material").strip()) or "Material"
        name = next(n for i in itertools.count(1) if (n := valid if i == 1 else f"{valid}_{i}") not in used)
        used.add(name)
        result[name] = material
    return result


def world_matrix(prim, cache):
    # USD は行ベクトル、trimesh は列ベクトル
    return np.array(cache.GetLocalToWorldTransform(prim)).T


def texture_image(connected):
    path = connected.GetInput("file").Get()
    return Image.open(path.resolvedPath or path.path)


def to_material(material, originals):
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
    name = material.GetPrim().GetName()
    color = (1.0, 1.0, 1.0) if "diffuseColor" in textures else values.get("diffuseColor", (0.8, 0.8, 0.8))
    # transmission は USD で不透明度に畳まれているので、元の不透明度に戻して拡張で渡す
    original = originals.get(name)
    opacity = original.rgba[3] if original is not None and original.rgba and original.transmission else values.get("opacity", 1.0)
    result = PBRMaterial(
        name=name,
        baseColorFactor=[*color, opacity],
        metallicFactor=values.get("metallic", 0.0),
        roughnessFactor=values.get("roughness", 0.5),
        emissiveFactor=values.get("emissiveColor"),
        alphaMode="BLEND" if opacity < 1.0 else None,
        doubleSided=True,
    )
    for input_name, texture in textures.items():
        if input_name == "diffuseColor":
            result.baseColorTexture = texture_image(texture)
        elif input_name == "normal":
            result.normalTexture = texture_image(texture)
        elif input_name == "opacity":
            result.alphaMode = "MASK" if "opacityThreshold" in values else "BLEND"
        else:
            warn(f"{name}: {input_name} のテクスチャは移していない")
    return result


def extensions_of(material):
    """元の材質 -> (glTF の材質拡張, 材質の extras)"""
    extensions, extras = {}, {}
    if material.clearcoat:
        # 未指定の粗さは USDCraft の Workbench と同じ 0.2
        roughness = 0.2 if material.clearcoat_roughness is None else float(material.clearcoat_roughness)
        extensions["KHR_materials_clearcoat"] = {"clearcoatFactor": float(material.clearcoat), "clearcoatRoughnessFactor": roughness}
        extras.update(clearcoat=float(material.clearcoat), clearcoat_roughness=roughness)
    if material.transmission:
        extensions["KHR_materials_transmission"] = {"transmissionFactor": float(material.transmission)}
        extras["transmission"] = float(material.transmission)
        # ior は透過する材質でだけ意味を持つ
        if material.ior is not None:
            extensions["KHR_materials_ior"] = {"ior": float(material.ior)}
            extras["ior"] = float(material.ior)
    return extensions, extras


def add_material_extensions(glb_path, originals):
    """trimesh は材質の拡張を書けないため、書き出した .glb の JSON に足す"""
    data = Path(glb_path).read_bytes()
    json_length = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20 : 20 + json_length])
    used = set(gltf.get("extensionsUsed", []))
    for material in gltf.get("materials", []):
        original = originals.get(material.get("name"))
        if original is None:
            continue
        extensions, extras = extensions_of(original)
        if extensions:
            material.setdefault("extensions", {}).update(extensions)
            material.setdefault("extras", {}).update(extras)
            used.update(extensions)
    if not used:
        return
    gltf["extensionsUsed"] = sorted(used)
    chunk = json.dumps(gltf, separators=(",", ":")).encode()
    chunk += b" " * (-len(chunk) % 4)
    rest = data[20 + json_length :]
    header = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(chunk) + len(rest))
    Path(glb_path).write_bytes(header + struct.pack("<I4s", len(chunk), b"JSON") + chunk + rest)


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


def to_trimeshes(prim, originals):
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
    has_uv = bool(st and st.HasValue())
    if has_uv:
        corners.append(per_corner(st.ComputeFlattened(), st.GetInterpolation(), point_index, face_index))
    corners = np.hstack(corners)

    # 多角形は扇形に三角形へ分ける
    start = np.cumsum(counts) - counts
    triangles = np.array([(s, s + i, s + i + 1) for s, n in zip(start, counts) for i in range(1, n - 1)])
    triangle_face = np.repeat(np.arange(len(counts)), np.maximum(counts - 2, 0))

    binding = UsdShade.MaterialBindingAPI(prim)
    groups, rest = [], np.ones(len(counts), dtype=bool)
    for subset in binding.GetMaterialBindSubsets():
        faces = np.asarray(subset.GetIndicesAttr().Get())
        groups.append((UsdShade.MaterialBindingAPI(subset).ComputeBoundMaterial()[0], np.isin(triangle_face, faces)))
        rest[faces] = False
    groups.append((binding.ComputeBoundMaterial()[0], rest[triangle_face]))

    for material, mask in groups:
        if not mask.any():
            continue
        vertices, faces = np.unique(corners[triangles[mask]].reshape(-1, corners.shape[1]), axis=0, return_inverse=True)
        yield trimesh.Trimesh(
            vertices=vertices[:, :3],
            faces=faces.reshape(-1, 3),
            vertex_normals=vertices[:, 3:6] if normals else None,
            visual=TextureVisuals(uv=vertices[:, -2:] if has_uv else None, material=to_material(material, originals)),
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


def convert(usd_path, glb_path, originals):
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
        for part in to_trimeshes(prim, originals):
            base = f"{link.name if link else root}_{label}"
            name = next(n for i in itertools.count(1) if (n := base if i == 1 else f"{base}_{i}") not in scene.graph.nodes)
            scene.add_geometry(
                part, node_name=name, geom_name=name, parent_node_name=link.name if link else root, transform=matrix
            )
    if not scene.geometry:
        raise ValueError("メッシュが1つも無い")
    scene.export(str(glb_path), file_type="glb", include_normals=True)
    add_material_extensions(glb_path, originals)
    return len(frames), sum(len(g.faces) for g in scene.geometry.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", type=Path, nargs="+", help="model.py (複数可)")
    parser.add_argument("-o", "--output", type=Path, required=True, help="出力先のディレクトリ")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    failed = []
    for model in args.models:
        start = time.monotonic()
        print(f"{model}:")
        try:
            usd_dir = (args.output / model.stem).resolve()
            usd_path, object_model = compile_model(model.resolve(), usd_dir)
            glb_path = args.output / f"{model.stem}.glb"
            parts, triangles = convert(usd_path, glb_path, material_info(object_model))
            print(f"  OK {glb_path} 部品 {parts}、三角形 {triangles} ({time.monotonic() - start:.1f}s)")
        except Exception:  # noqa: BLE001 - 1つが失敗しても残りのモデルは続ける
            failed.append(model)
            print(f"  NG ({time.monotonic() - start:.1f}s)\n" + traceback.format_exc())
    if failed:
        sys.exit(f"失敗: {', '.join(map(str, failed))}")


if __name__ == "__main__":
    main()
