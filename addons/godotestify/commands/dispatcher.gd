extends RefCounted

const Observer = preload("../observation/observer.gd")
const Element = preload("../observation/element.gd")
const Registry = preload("../diagnostics/state_registry.gd")
const LogBuffer = preload("../diagnostics/log_buffer.gd")
const Capture = preload("../diagnostics/capture.gd")
const Audit = preload("../diagnostics/audit.gd")
const Validation = preload("validation.gd")
const Action = preload("../actions/action_spec.gd")
const Runner = preload("../actions/action_runner.gd")
const Condition = preload("../expectations/condition_spec.gd")
const Evaluator = preload("../expectations/evaluator.gd")
var _tree: SceneTree
var _observer: Observer
var _registry: Registry
var _logs: LogBuffer
var _directory: String
var _previous: String = ""


func _init(tree: SceneTree, registry: Registry, logs: LogBuffer, directory: String) -> void:
	_tree = tree
	_observer = Observer.new(tree)
	_registry = registry
	_logs = logs
	_directory = directory


func dispatch(operation: String, arguments: Dictionary) -> Dictionary[String, Variant]:
	var error: String = Validation.new().validate(operation, arguments)
	if not error.is_empty():
		return {"ok": false, "message": error}
	var result: Dictionary[String, Variant] = {"ok": true, "message": ""}
	match operation:
		"ping":
			result.merge(
				{
					"project": ProjectSettings.get_setting("application/config/name", ""),
					"pid": OS.get_process_id(),
					"scene": str(_tree.current_scene.name) if _tree.current_scene != null else "",
					"godot": Engine.get_version_info().string,
					"protocolVersion": "1",
					"headless": DisplayServer.get_name() == "headless"
				}
			)
		"ops":
			result["ops"] = Validation.OPERATIONS.keys()
		"observe":
			var text: String = _describe(str(arguments.get("scope", "visible")) == "all")
			result["text"] = _diff(text) if arguments.get("diffOnly", false) else text
			_previous = text
		"find":
			var lines: Array[String] = []
			for element: Element in _observer.elements(
				str(arguments.get("scope", "visible")) == "all"
			):
				if (
					(arguments.get("label", "") == "" or arguments.get("label", "") in element.text)
					and (
						arguments.get("kind", "") == ""
						or element.control.is_class(str(arguments.get("kind", "")))
					)
				):
					lines.append(element.line())
			result["text"] = "\n".join(lines)
		"act", "wait":
			result = await _interactive(operation, arguments)
		"logs":
			result["text"] = _logs.tail(
				_integer(arguments, "count", 40), str(arguments.get("level", "all")) == "error"
			)
		"audit":
			result["issues"] = Audit.new().inspect(_observer)
			var issues: Array[String] = result.issues
			result["text"] = "\n".join(issues)
		"capture":
			return await Capture.new().capture(
				_tree.root, _directory, str(arguments.get("name", "capture"))
			)
	if arguments.get("capture", false):
		var captured: Dictionary[String, Variant] = await Capture.new().capture(
			_tree.root, _directory, "capture-%d" % Time.get_ticks_msec()
		)
		if not captured.ok:
			result["ok"] = false
			result["message"] = str(result.get("message", "")) + " " + str(captured.message)
		var removed_ok: bool = captured.erase("ok")
		assert(removed_ok)
		var removed_message: bool = captured.erase("message")
		assert(removed_message)
		result.merge(captured, true)
	return result


func _describe(include_hidden: bool = false, geometry: bool = false) -> String:
	var result: String = _observer.describe(include_hidden, geometry)
	var states: Dictionary[String, Variant] = _registry.snapshot()
	var keys: Array[String] = states.keys()
	keys.sort()
	for key: String in keys:
		result += "\nstate: %s=%s" % [key, JSON.stringify(states[key])]
	return result


func _diff(text: String) -> String:
	var lines: Array[String] = []
	for line: String in _previous.split("\n"):
		if not line in text.split("\n"):
			lines.append("- " + line)
	for line: String in text.split("\n"):
		if not line in _previous.split("\n"):
			lines.append("+ " + line)
	return "\n".join(lines)


func _interactive(operation: String, arguments: Dictionary) -> Dictionary[String, Variant]:
	var errors_before: int = _logs.error_count()
	var before: String = _describe()
	var conditions: Array[Condition] = []
	for condition: Dictionary in arguments.get("expect", []):
		conditions.append(Condition.new(condition))
	var evaluator: Evaluator = Evaluator.new(_observer, _registry, _tree)
	var result: Dictionary[String, Variant] = {"ok": true, "message": ""}
	if operation == "act":
		var runner: Runner = Runner.new(_tree, _observer)
		for step: Dictionary in arguments.get("steps", [arguments.get("action", {})]):
			var error: String = await runner.execute(
				Action.new(step), _integer(arguments, "readyTimeoutMs", 5000)
			)
			await _tree.process_frame
			if not error.is_empty():
				return {"ok": false, "message": error, "text": _describe()}
		result["settled"] = await _settle(
			_integer(arguments, "settleMs", 150), _integer(arguments, "settleTimeoutMs", 2000)
		)
	var deadline: int = Time.get_ticks_msec() + _integer(arguments, "timeoutMs", 5000)
	while true:
		var failures: Array[String] = evaluator.evaluate(conditions, before, _logs, errors_before)
		if failures.is_empty() or operation == "act" or Time.get_ticks_msec() >= deadline:
			result["ok"] = failures.is_empty()
			result["expectFailures"] = failures
			result["message"] = "" if failures.is_empty() else "条件が成立しません: " + str(failures)
			result["text"] = evaluator.observation
			return result
		await _tree.process_frame
	return result


func _settle(duration: int, timeout: int) -> bool:
	var started: int = Time.get_ticks_msec()
	var stable_since: int = started
	var previous: String = _describe(false, true)
	while Time.get_ticks_msec() - started < timeout:
		await _tree.process_frame
		var current: String = _describe(false, true)
		if current != previous:
			previous = current
			stable_since = Time.get_ticks_msec()
		if Time.get_ticks_msec() - stable_since >= duration:
			return true
	return false


func _integer(values: Dictionary, key: String, fallback: int) -> int:
	var number: float = values.get(key, fallback)
	return int(number)
