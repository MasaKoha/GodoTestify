extends RefCounted

enum Kind {NONE, CLICK, POINT, HOVER, DRAG, TEXT, KEY, INPUT, FOCUS, SCROLL, SCROLL_TO, SELECT, SET}

var kind: Kind = Kind.NONE
var target: String = ""
var text: String = ""
var chord: String = ""
var input_name: String = ""
var append: bool = false
var button: MouseButton = MOUSE_BUTTON_LEFT
var double_click: bool = false
var point: Vector2
var from_target: String = ""
var to_target: String = ""
var from_point: Vector2
var to_point: Vector2
var duration: int = 0
var scroll_count: int = 0
var item: String = ""
var value: float = 0


func _init(action: Dictionary) -> void:
	if action.has("click"):
		kind = Kind.CLICK
		target = action.click
		button = {
			"left": MOUSE_BUTTON_LEFT, "right": MOUSE_BUTTON_RIGHT, "middle": MOUSE_BUTTON_MIDDLE
		}[action.get("button", "left")]
		double_click = action.get("double", false)
	elif action.has("point"):
		kind = Kind.POINT
		var coordinates: Array = action.point
		point = _point(coordinates)
	elif action.has("drag"):
		kind = Kind.DRAG
		var drag: Dictionary = action.drag
		if drag.from is String:
			from_target = drag.from
		else:
			from_point = _point(_coordinates(drag.from))
		if drag.to is String:
			to_target = drag.to
		else:
			to_point = _point(_coordinates(drag.to))
		duration = _integer(drag, "ms", 200)
	elif action.has("text"):
		kind = Kind.TEXT
		target = action.target
		text = action.text
		append = action.get("append", false)
	elif action.has("key"):
		kind = Kind.KEY
		chord = action.key
	elif action.has("input"):
		kind = Kind.INPUT
		input_name = action.input
		duration = _integer(action, "ms", 0)
	else:
		for operation: String in ["hover", "focus", "scroll", "scrollTo", "select", "set"]:
			if action.has(operation):
				target = action[operation]
				kind = {
					"hover": Kind.HOVER,
					"focus": Kind.FOCUS,
					"scroll": Kind.SCROLL,
					"scrollTo": Kind.SCROLL_TO,
					"select": Kind.SELECT,
					"set": Kind.SET
				}[operation]
		scroll_count = _integer(action, "y", 0)
		item = action.get("item", "")
		value = action.get("value", 0)


func _coordinates(raw_coordinates: Variant) -> Array:
	var coordinates: Array = raw_coordinates
	return coordinates


func _point(coordinates: Array) -> Vector2:
	var x: float = coordinates[0]
	var y: float = coordinates[1]
	return Vector2(x, y)


func _integer(values: Dictionary, key: String, fallback: int) -> int:
	var number: float = values.get(key, fallback)
	return int(number)
