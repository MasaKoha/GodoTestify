extends RefCounted

const Condition = preload("condition_spec.gd")
const Observer = preload("../observation/observer.gd")
const Element = preload("../observation/element.gd")
const Registry = preload("../diagnostics/state_registry.gd")
const Audit = preload("../diagnostics/audit.gd")
const LogBuffer = preload("../diagnostics/log_buffer.gd")
var observation: String
var _observer: Observer
var _registry: Registry
var _tree: SceneTree


func _init(observer: Observer, registry: Registry, tree: SceneTree) -> void:
	_observer = observer
	_registry = registry
	_tree = tree


func evaluate(
	conditions: Array[Condition], before: String, logs: LogBuffer, errors_before: int
) -> Array[String]:
	var failures: Array[String] = []
	var visible: String = _observer.describe()
	var states: Dictionary[String, Variant] = _registry.snapshot()
	var state_keys: Array[String] = states.keys()
	state_keys.sort()
	for state_key: String in state_keys:
		visible += "\nstate: %s=%s" % [state_key, JSON.stringify(states[state_key])]
	observation = visible
	for condition: Condition in conditions:
		var passed: bool = false
		var actual: String = visible
		var kind: Condition.Kind = condition.kind
		match kind:
			Condition.Kind.TEXT_VISIBLE, Condition.Kind.TEXT_ABSENT:
				var found: bool = false
				for element: Element in _observer.elements():
					found = found or condition.text in element.text
				passed = found if kind == Condition.Kind.TEXT_VISIBLE else not found
			Condition.Kind.SCENE:
				actual = str(_tree.current_scene.name) if _tree.current_scene != null else ""
				passed = actual == condition.text
			Condition.Kind.CHANGED:
				passed = before != visible
			Condition.Kind.NO_ERROR:
				passed = logs.error_count() == errors_before
			Condition.Kind.AUDIT_CLEAN:
				var issues: Array[String] = Audit.new().inspect(_observer)
				actual = str(issues)
				passed = issues.is_empty()
			Condition.Kind.STATE:
				var values: Dictionary[String, Variant] = states
				actual = str(values.get(condition.key, "未登録"))
				passed = (
					values.has(condition.key)
					and _compare(
						values[condition.key],
						condition.comparison,
						JSON.parse_string(condition.expected_json)
					)
				)
			_:
				var matches: Array[Element] = _observer.resolve(condition.target, false)
				actual = str(matches.size()) + " 件"
				if kind == Condition.Kind.ABSENT:
					passed = matches.is_empty()
				elif matches.size() == 1:
					var element: Element = matches[0]
					actual = element.line()
					match kind:
						Condition.Kind.EXISTS:
							passed = true
						Condition.Kind.ENABLED:
							passed = not element.disabled()
						Condition.Kind.DISABLED:
							passed = element.disabled()
						Condition.Kind.FOCUSED:
							passed = element.control.has_focus()
						Condition.Kind.CHECKED:
							passed = element.checked()
						Condition.Kind.UNCHECKED:
							passed = not element.checked()
		if not passed:
			failures.append("%s actual=%s" % [condition.description, actual])
	return failures


func _compare(actual: Variant, operation: Condition.Comparison, expected: Variant) -> bool:
	var compatible: bool = (
		typeof(actual) == typeof(expected)
		or ((actual is int or actual is float) and (expected is int or expected is float))
	)
	if not compatible:
		return operation == Condition.Comparison.NE
	if operation == Condition.Comparison.EQ:
		return actual == expected
	if operation == Condition.Comparison.NE:
		return actual != expected
	if operation == Condition.Comparison.CONTAINS:
		return (
			(actual is String and expected is String and expected in actual)
			or (actual is Array and expected in actual)
		)
	if not ((actual is int or actual is float) and (expected is int or expected is float)):
		return false
	match operation:
		Condition.Comparison.LT:
			return actual < expected
		Condition.Comparison.LE:
			return actual <= expected
		Condition.Comparison.GT:
			return actual > expected
		Condition.Comparison.GE:
			return actual >= expected
	return false
