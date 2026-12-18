extends Logger

var _mutex: Mutex = Mutex.new()
var _lines: Array[String] = []
var _errors: int = 0


func _log_message(message: String, error: bool) -> void:
	_store(message, error)


func _log_error(
	function: String,
	file: String,
	line: int,
	code: String,
	rationale: String,
	_editor_notify: bool,
	error_type: int,
	_script_backtraces: Array[ScriptBacktrace]
) -> void:
	var warning: bool = error_type == Logger.ERROR_TYPE_WARNING
	_store(
		(
			("WARNING: " if warning else "")
			+ "%s:%d %s %s %s" % [file, line, function, code, rationale]
		),
		not warning
	)


func _store(message: String, error: bool) -> void:
	_mutex.lock()
	if error:
		_errors += 1
	_lines.append(("ERROR: " if error else "") + message.strip_edges())
	if _lines.size() > 1000:
		_lines = _lines.slice(1)
	_mutex.unlock()


func error_count() -> int:
	_mutex.lock()
	var result: int = _errors
	_mutex.unlock()
	return result


func tail(count: int, errors_only: bool) -> String:
	_mutex.lock()
	var selected: Array[String] = []
	for line: String in _lines:
		if not errors_only or line.begins_with("ERROR:"):
			selected.append(line)
	var result: String = "\n".join(selected.slice(maxi(0, selected.size() - count)))
	_mutex.unlock()
	return result
