@tool
extends EditorScenePostImport
## build.py が出した .glb の import script。
## Godot の glTF 読み込みは clearcoat・transmission の拡張を読まないため、材質の extras から当てる。


func _post_import(scene: Node) -> Object:
	var done := {}
	for node in scene.find_children("*", "MeshInstance3D", true, false):
		var mesh: Mesh = (node as MeshInstance3D).mesh
		if mesh == null:
			continue
		for i in mesh.get_surface_count():
			var material := mesh.surface_get_material(i) as BaseMaterial3D
			# 同じ材質を複数の面で使うと、不透明度を何度も下げてしまうため1回だけ当てる
			if material != null and material.has_meta("extras") and not done.has(material):
				done[material] = true
				_apply(material, material.get_meta("extras"))
	return scene


func _apply(material: BaseMaterial3D, extras: Dictionary) -> void:
	if extras.has("clearcoat"):
		material.clearcoat_enabled = true
		material.clearcoat = extras["clearcoat"]
		material.clearcoat_roughness = extras.get("clearcoat_roughness", 0.01)
	if extras.has("transmission"):
		# 屈折 (ior) は画面のテクスチャを使い重いため当てず、透過の分だけ不透明度を下げる
		material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		material.albedo_color.a *= 1.0 - float(extras["transmission"])
