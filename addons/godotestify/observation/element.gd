extends RefCounted

var control: Control
var path: String
var text: String
var clipped: bool = false
var blocked: String = ""
var rectangle: Rect2


func _init(value: Control, identifier: String, label: String) -> void:
	control = value
	path = identifier
	text = label
	rectangle = control.get_global_transform_with_canvas() * Rect2(Vector2.ZERO, control.size)


func disabled() -> bool:
	if control is BaseButton:
		var button: BaseButton = control
		return button.disabled
	if control is LineEdit:
		var field: LineEdit = control
		return not field.editable
	if control is TextEdit:
		var field: TextEdit = control
		return not field.editable
	if control is Slider:
		var slider: Slider = control
		return not slider.editable
	return false


func checked() -> bool:
	if control is BaseButton:
		var button: BaseButton = control
		return button.button_pressed
	return false


func reason() -> String:
	if not control.is_visible_in_tree():
		return "hidden"
	if disabled():
		return "disabled"
	if clipped:
		return "clipped"
	if not blocked.is_empty():
		return "blocked:" + blocked
	return ""


func line() -> String:
	var result: String = "[%s] %s" % [control.get_class(), path]
	if not text.is_empty():
		result += " 「" + text.replace("\n", "\\n") + "」"
	if control is LineEdit:
		var field: LineEdit = control
		if field.secret:
			result += " secretLength=%d" % field.text.length()
	if control is Range:
		var range_control: Range = control
		result += (
			" value=%s min=%s max=%s"
			% [range_control.value, range_control.min_value, range_control.max_value]
		)
	if disabled():
		result += " !disabled"
	if control.has_focus():
		result += " *focused"
	if control is BaseButton:
		var button: BaseButton = control
		if button.toggle_mode and not (button is OptionButton or button is MenuButton):
			result += " checked" if checked() else " unchecked"
	if not control.is_visible_in_tree():
		result += " hidden"
	if clipped:
		result += " [clipped]"
	if not blocked.is_empty():
		result += " blocked:" + blocked
	return result
