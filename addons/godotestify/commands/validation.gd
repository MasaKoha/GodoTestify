extends RefCounted

const OPERATIONS: Dictionary[String, Dictionary] = {
	"ping": {},
	"ops": {},
	"audit": {},
	"observe": {"scope": "scope", "diffOnly": "bool", "capture": "bool"},
	"find": {"scope": "scope", "label": "String", "kind": "String"},
	"act":
	{
		"action": "Dictionary",
		"steps": "Array",
		"expect": "Array",
		"settleMs": "number",
		"settleTimeoutMs": "number",
		"readyTimeoutMs": "number",
		"capture": "bool"
	},
	"wait": {"expect": "Array", "timeoutMs": "number"},
	"capture": {"name": "String"},
	"logs": {"count": "number", "level": "level"}
}
const ACTIONS: Array[String] = [
	"click",
	"point",
	"hover",
	"drag",
	"text",
	"key",
	"input",
	"focus",
	"scroll",
	"scrollTo",
	"select",
	"set"
]
const EXPECTATIONS: Dictionary[String, Array] = {
	"textVisible": ["value"],
	"textAbsent": ["value"],
	"exists": ["target"],
	"absent": ["target"],
	"enabled": ["target"],
	"disabled": ["target"],
	"focused": ["target"],
	"checked": ["target"],
	"unchecked": ["target"],
	"scene": ["value"],
	"state": ["key", "op", "value"],
	"changed": [],
	"noError": [],
	"auditClean": []
}


func validate(operation: String, arguments: Dictionary) -> String:
	if not OPERATIONS.has(operation):
		return "op の候補: " + str(OPERATIONS.keys())
	var fields_for_operation: Dictionary = OPERATIONS[operation]
	var error: String = _fields(arguments, fields_for_operation)
	if not error.is_empty():
		return error
	if operation == "act":
		if arguments.has("action") == arguments.has("steps"):
			return "action または steps の片方を指定してください"
		var steps: Array = arguments.get("steps", [arguments.get("action", {})])
		if steps.is_empty():
			return "steps は空にできません"
		for step: Variant in steps:
			if not step is Dictionary:
				return "steps の候補型: Dictionary"
			var action: Dictionary = step
			error = _action(action)
			if not error.is_empty():
				return error
	for raw_condition: Variant in arguments.get("expect", []):
		if not raw_condition is Dictionary:
			return "expect の候補型: Dictionary"
		var condition: Dictionary = raw_condition
		if not EXPECTATIONS.has(condition.get("kind", "")):
			return "expect.kind の候補: " + str(EXPECTATIONS.keys())
		var kind: String = condition.kind
		var fields: Dictionary = {"kind": "String"}
		for field: String in EXPECTATIONS[kind]:
			fields[field] = "any" if field == "value" and kind == "state" else "String"
		error = _fields(condition, fields)
		if not error.is_empty():
			return error
		for field: String in EXPECTATIONS[kind]:
			if not condition.has(field):
				return "expect の必須キー: " + str(EXPECTATIONS[kind])
		if kind == "state" and not condition.op in ["eq", "ne", "lt", "le", "gt", "ge", "contains"]:
			return "state.op の候補: eq ne lt le gt ge contains"
	return ""


func _fields(values: Dictionary, fields: Dictionary) -> String:
	for key: Variant in values:
		if not fields.has(key):
			return "知らないキー %s。候補: %s" % [key, fields.keys()]
		var expected: String = fields[key]
		var value: Variant = values[key]
		var valid: bool = expected == "any" or type_string(typeof(value)) == expected
		if expected == "number":
			valid = (
				(value is int or value is float)
				and is_finite(float(str(value)))
				and value >= 0
				and value <= 600000
			)
		elif expected == "signed":
			valid = (
				(value is int or value is float)
				and is_finite(float(str(value)))
				and absf(float(str(value))) <= 10000
			)
		elif expected == "scope":
			valid = value is String and value in ["visible", "all"]
		elif expected == "level":
			valid = value is String and value in ["all", "error"]
		if not valid:
			return "%s の候補型または値: %s" % [key, expected]
	return ""


func _action(action: Dictionary) -> String:
	var selected: Array[String] = []
	for key: String in ACTIONS:
		if action.has(key):
			selected.append(key)
	if selected.size() != 1:
		return "操作を1つ指定。候補: " + str(ACTIONS)
	var name: String = selected[0]
	var fields: Dictionary = {name: "String"}
	match name:
		"click":
			fields.merge({"button": "String", "double": "bool"})
		"point":
			fields[name] = "Array"
		"drag":
			fields[name] = "Dictionary"
		"text":
			fields.merge({"target": "String", "append": "bool"})
		"input":
			fields["ms"] = "number"
		"scroll":
			fields["y"] = "signed"
		"select":
			fields["item"] = "String"
		"set":
			fields["value"] = "any"
	var error: String = _fields(action, fields)
	if not error.is_empty():
		return error
	for required: String in (
		{"text": ["target"], "scroll": ["y"], "select": ["item"], "set": ["value"]}.get(name, [])
	):
		if not action.has(required):
			return "必須キー: " + required
	if name == "set" and not (action.value is int or action.value is float):
		return "value の候補型: number"
	if name == "click" and not action.get("button", "left") in ["left", "right", "middle"]:
		return "button の候補: left right middle"
	if name == "point" and not _point(action.point):
		return "point の候補型: [number, number]"
	if name == "drag":
		var drag: Dictionary = action.drag
		error = _fields(drag, {"from": "any", "to": "any", "ms": "number"})
		if not error.is_empty():
			return error
		for endpoint: String in ["from", "to"]:
			var value: Variant = drag.get(endpoint)
			if not ((value is String and value != "") or _point(value)):
				return "drag の必須 from/to: 空でない経路または [number, number]"
	if name == "key":
		var chord: String = action.key
		var parts: PackedStringArray = chord.split("+")
		if OS.find_keycode_from_string(parts[-1]) == KEY_NONE:
			return "key の候補: Enter Escape Tab Space A-Z F1-F12"
		for index: int in parts.size() - 1:
			if not parts[index] in ["Ctrl", "Alt", "Shift", "Meta"]:
				return "修飾キーの候補: Ctrl Alt Shift Meta"
	if name == "input" and not InputMap.has_action(StringName(str(action.input))):
		return "input の候補: " + str(InputMap.get_actions())
	return ""


func _point(value: Variant) -> bool:
	if not value is Array:
		return false
	var coordinates: Array = value
	return (
		coordinates.size() == 2
		and (coordinates[0] is float or coordinates[0] is int)
		and (coordinates[1] is float or coordinates[1] is int)
		and is_finite(float(str(coordinates[0])))
		and is_finite(float(str(coordinates[1])))
	)
