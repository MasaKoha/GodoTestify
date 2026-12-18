extends Node

const Registry = preload("diagnostics/state_registry.gd")
const LogBuffer = preload("diagnostics/log_buffer.gd")
const Dispatcher = preload("commands/dispatcher.gd")
const Mailbox = preload("mailbox/mailbox.gd")
var _registry: Registry = Registry.new()
var _logs: LogBuffer
var _mailbox: Mailbox


func _enter_tree() -> void:
	set_process(false)
	if not OS.is_debug_build():
		return
	var directory: String = OS.get_environment("GODOTESTIFY_MAILBOX")
	if directory.is_empty():
		directory = ProjectSettings.globalize_path("res://DebugOutput/agent-mailbox")
	if not FileAccess.file_exists(directory.path_join(".enabled")):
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


func _ready() -> void:
	set_process(_mailbox != null)


func register_state(key: String, callback: Callable) -> void:
	_registry.register_state(key, callback)


func _process(_delta: float) -> void:
	_mailbox.poll()


func _exit_tree() -> void:
	if _logs != null:
		OS.remove_logger(_logs)
