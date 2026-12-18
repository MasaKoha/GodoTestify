extends RefCounted

const SAMPLE_SIZE: int = 32
const COLOR_TOLERANCE: float = 0.02
const MAX_DIFFERENT_PIXELS: int = 10


func capture(viewport: Viewport, directory: String, name: String) -> Dictionary[String, Variant]:
	if DisplayServer.get_name() == "headless":
		return {"ok": false, "message": "ヘッドレスでは撮影できません"}
	if name.get_file() != name or name in ["", ".", ".."]:
		return {"ok": false, "message": "name はファイル名で指定してください"}
	for frame: int in 2:
		await RenderingServer.frame_post_draw
		if not is_instance_valid(viewport) or not viewport.is_inside_tree():
			return {"ok": false, "message": "撮影前に画面が閉じられました"}
	var shots: String = directory.path_join("shots")
	var created: Error = DirAccess.make_dir_recursive_absolute(shots)
	if created != OK:
		return {"ok": false, "message": error_string(created)}
	var image: Image = viewport.get_texture().get_image()
	var path: String = shots.path_join(name + ".png")
	var error: Error = image.save_png(path)
	return {
		"ok": error == OK,
		"message": error_string(error),
		"path": path,
		"width": image.get_width(),
		"height": image.get_height(),
		"blank": is_blank(image)
	}


func is_blank(image: Image) -> bool:
	var sample: Image = image.duplicate()
	sample.resize(SAMPLE_SIZE, SAMPLE_SIZE, Image.INTERPOLATE_BILINEAR)
	var average: Color = Color(0, 0, 0, 0)
	for y: int in SAMPLE_SIZE:
		for x: int in SAMPLE_SIZE:
			average += sample.get_pixel(x, y)
	average /= float(SAMPLE_SIZE * SAMPLE_SIZE)
	var different: int = 0
	for y: int in sample.get_height():
		for x: int in sample.get_width():
			var pixel: Color = sample.get_pixel(x, y)
			if (
				maxf(
					maxf(absf(pixel.r - average.r), absf(pixel.g - average.g)),
					maxf(absf(pixel.b - average.b), absf(pixel.a - average.a))
				)
				> COLOR_TOLERANCE
			):
				different += 1
	return different <= MAX_DIFFERENT_PIXELS
