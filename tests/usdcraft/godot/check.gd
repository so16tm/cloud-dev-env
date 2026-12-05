extends SceneTree
## CI 用: 取り込んだ cabinet.glb に、塗装の clearcoat・ガラスの透け・扉の関節の情報が残っているか


func _init() -> void:
	var scene: Node = (load("res://cabinet.glb") as PackedScene).instantiate()
	var materials := {}
	for node in scene.find_children("*", "MeshInstance3D", true, false):
		var mesh: Mesh = (node as MeshInstance3D).mesh
		for i in mesh.get_surface_count():
			var material := mesh.surface_get_material(i) as BaseMaterial3D
			materials[material.resource_name] = material
	var paint: BaseMaterial3D = materials.get("red_paint")
	var glass: BaseMaterial3D = materials.get("glass")
	var door := scene.find_child("door", true, false)
	var extras: Dictionary = door.get_meta("extras", {}) if door else {}
	var ok: bool = (
		paint != null and paint.clearcoat_enabled and is_equal_approx(paint.clearcoat, 0.8)
		and glass != null and glass.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA and glass.albedo_color.a < 0.2
		and extras.get("type") == "revolute" and is_equal_approx(extras.get("upper", 0.0), deg_to_rad(100.0))
		and scene.find_child("body_bolt_0", true, false) != null
	)
	print("USDCRAFT_GLB_OK" if ok else "USDCRAFT_GLB_NG materials=%s extras=%s" % [materials, extras])
	quit(0 if ok else 1)
