extends SceneTree

const Capture = preload("res://addons/godotestify/diagnostics/capture.gd")


func _initialize() -> void:
	var image: Image = Image.create(1024, 1024, false, Image.FORMAT_RGBA8)
	image.fill(Color.WHITE)
	var capture: Capture = Capture.new()
	if not capture.is_blank(image):
		quit(1)
		return
	image.fill_rect(Rect2i(0, 0, 512, 512), Color.BLACK)
	if capture.is_blank(image):
		quit(1)
		return
	image.resize(32, 32)
	image.fill(Color.WHITE)
	image.set_pixel(0, 0, Color.BLACK)
	if not capture.is_blank(image):
		print("FAIL nearly_uniform_blank")
		quit(1)
		return
	print("PASS blank_detection")
	quit()
