extends Node

const Registry = preload("diagnostics/state_registry.gd")
const LogBuffer = preload("diagnostics/log_buffer.gd")
const Dispatcher = preload("commands/dispatcher.gd")
const Mailbox = preload("mailbox/mailbox.gd")
var _registry: Registry = Registry.new()
var _logs: LogBuffer
var _mailbox: Mailbox
var _session: String = ""


func _enter_tree() -> void:
	set_process(false)
	if not OS.is_debug_build():
		return
	var directory: String = OS.get_environment("GODOTESTIFY_MAILBOX")
	if directory.is_empty():
		directory = ProjectSettings.globalize_path("res://DebugOutput/agent-mailbox")
	if not FileAccess.file_exists(directory.path_join(".enabled")):
		return
	if not _register_session(directory):
		return
	process_mode = Node.PROCESS_MODE_ALWAYS
	if DisplayServer.get_name() == "headless":
		# 窓が無いと解像度の指定が効かず、余白を広げる設定のままでは画面が正方形になる。
		get_tree().root.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	var ignored: FileAccess = FileAccess.open(directory.path_join(".gdignore"), FileAccess.WRITE)
	if ignored != null:
		ignored.close()
	_logs = LogBuffer.new()
	OS.add_logger(_logs)
	_mailbox = Mailbox.new(directory, Dispatcher.new(get_tree(), _registry, _logs, directory))
	set_process(true)


func _register_session(directory: String) -> bool:
	# 最初のフレームより前に登録する。同期ロードやデバッガで止まっても有効。
	var key: String = OS.get_environment("GODOTESTIFY_LAUNCH_ID")
	if key.length() != 32 or not key.is_valid_hex_number():
		key = Crypto.new().generate_random_bytes(16).hex_encode()
	var path: String = directory.path_join(".game-%d-%s" % [OS.get_process_id(), key])
	var record: FileAccess = FileAccess.open(path, FileAccess.WRITE)
	if record == null:
		push_error("ゲームの起動を記録できません: " + error_string(FileAccess.get_open_error()))
		return false
	record.close()
	_session = path
	return true


func _ready() -> void:
	set_process(_mailbox != null)


func register_state(key: String, callback: Callable) -> void:
	_registry.register_state(key, callback)


func _process(_delta: float) -> void:
	_mailbox.poll()


func _exit_tree() -> void:
	if _logs != null:
		OS.remove_logger(_logs)
	if not _session.is_empty():
		var removed: Error = DirAccess.remove_absolute(_session)
		if removed != OK and FileAccess.file_exists(_session):
			push_error("ゲームの起動記録を削除できません: " + error_string(removed))
