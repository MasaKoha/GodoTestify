extends RefCounted


func mouse(
	viewport: Viewport,
	position: Vector2,
	button: MouseButton = MOUSE_BUTTON_LEFT,
	double_click: bool = false
) -> void:
	hover(viewport, position)
	for pressed: bool in [true, false]:
		var event: InputEventMouseButton = InputEventMouseButton.new()
		event.position = position
		event.button_index = button
		event.pressed = pressed
		event.double_click = double_click
		viewport.push_input(event, true)


func hover(viewport: Viewport, position: Vector2, held: bool = false) -> void:
	var event: InputEventMouseMotion = InputEventMouseMotion.new()
	event.position = position
	event.button_mask = MOUSE_BUTTON_MASK_LEFT if held else 0
	viewport.push_input(event, true)


func key(viewport: Viewport, chord: String) -> void:
	var parts: PackedStringArray = chord.split("+")
	for pressed: bool in [true, false]:
		var event: InputEventKey = InputEventKey.new()
		event.keycode = OS.find_keycode_from_string(parts[-1])
		event.physical_keycode = event.keycode
		event.ctrl_pressed = "Ctrl" in parts
		event.shift_pressed = "Shift" in parts
		event.alt_pressed = "Alt" in parts
		event.meta_pressed = "Meta" in parts
		event.pressed = pressed
		viewport.push_input(event)


func action(viewport: Viewport, name: String, pressed: bool) -> void:
	var event: InputEventAction = InputEventAction.new()
	event.action = name
	event.pressed = pressed
	if pressed:
		Input.action_press(name)
	else:
		Input.action_release(name)
	viewport.push_input(event)
