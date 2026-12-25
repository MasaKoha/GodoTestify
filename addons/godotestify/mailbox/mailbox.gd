extends RefCounted

const Dispatcher = preload("../commands/dispatcher.gd")
var _directory: String
var _dispatcher: Dispatcher
var _busy: bool = false


func _init(directory: String, dispatcher: Dispatcher) -> void:
	_directory = directory
	_dispatcher = dispatcher
	for filename: String in DirAccess.get_files_at(_directory):
		if (
			(
				(filename.begins_with("req-") or filename.begins_with("res-"))
				and filename.ends_with(".json")
			)
			or filename.ends_with(".tmp")
		):
			var removed: Error = DirAccess.remove_absolute(_directory.path_join(filename))
			if removed != OK:
				push_error("前回のファイルを削除できません: " + error_string(removed))


func poll() -> void:
	if _busy:
		return
	var files: PackedStringArray = DirAccess.get_files_at(_directory)
	files.sort()
	for filename: String in files:
		if filename.begins_with("req-") and filename.ends_with(".json"):
			_busy = true
			_process(filename)
			return


func _process(filename: String) -> void:
	var began: int = Time.get_ticks_msec()
	var path: String = _directory.path_join(filename)
	var parser: JSON = JSON.new()
	var operation: String = ""
	var result: Dictionary[String, Variant] = {
		"ok": false, "message": "要求の候補: {op: String, args: JSONオブジェクトの文字列}"
	}
	if parser.parse(FileAccess.get_file_as_string(path)) == OK and parser.data is Dictionary:
		var request: Dictionary = parser.data
		if request.get("op") is String and request.get("args") is String and request.size() == 2:
			operation = request.op
			if parser.parse(str(request.args)) == OK and parser.data is Dictionary:
				var arguments: Dictionary = parser.data
				result = await _dispatcher.dispatch(operation, arguments)
	result["op"] = operation
	result["elapsedMs"] = Time.get_ticks_msec() - began
	var response: String = _directory.path_join(filename.replace("req-", "res-"))
	if FileAccess.file_exists(path):
		_publish(path, response, result)
	_busy = false


func _publish(path: String, response: String, result: Dictionary[String, Variant]) -> void:
	var stream: FileAccess = FileAccess.open(response + ".tmp", FileAccess.WRITE)
	if stream != null:
		if not stream.store_string(JSON.stringify(result)):
			push_error("応答を書き込めません")
		stream.close()
		var error: Error = DirAccess.rename_absolute(response + ".tmp", response)
		if error != OK:
			push_error("応答を公開できません: " + error_string(error))
	# 公開と同時にクライアントが時間切れで要求を取り消した場合は応答も残さない。
	var removed: Error = DirAccess.remove_absolute(path)
	if removed != OK:
		if FileAccess.file_exists(path):
			push_error("要求を削除できません: " + error_string(removed))
		elif FileAccess.file_exists(response):
			var discarded: Error = DirAccess.remove_absolute(response)
			if discarded != OK and FileAccess.file_exists(response):
				push_error("応答を削除できません: " + error_string(discarded))
