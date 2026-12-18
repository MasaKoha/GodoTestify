extends Control

const Agent = preload("res://addons/godotestify/godotestify.gd")
const SECOND: PackedScene = preload("second.tscn")
var _count: int = 0
var _animated: bool = false
var _physical_count: int = 0
@onready var _status: Label = %Status
@onready var _moving: Label = %Moving
@onready var _dialog: ConfirmationDialog = %Dialog


func _ready() -> void:
	for child: Node in get_tree().root.get_children():
		if child is Agent:
			var agent: Agent = child
			agent.register_state("sample.count", func() -> int: return _count)
			agent.register_state("sample.name", func() -> String: return "sample")
			agent.register_state("sample.physical", func() -> int: return _physical_count)


func _process(_delta: float) -> void:
	if _animated:
		_moving.text = str(Time.get_ticks_msec())


func _on_count() -> void:
	_count += 1
	_status.text = "Count: %d" % _count


func _on_pause() -> void:
	get_tree().paused = not get_tree().paused
	process_mode = Node.PROCESS_MODE_ALWAYS


func _on_freeze() -> void:
	Engine.time_scale = 0.0 if Engine.time_scale > 0 else 1.0


func _on_animate() -> void:
	_animated = not _animated


func _on_error() -> void:
	push_error("sample intentional error")


func _on_dialog() -> void:
	_dialog.popup_centered()


func _on_switch() -> void:
	var error: Error = get_tree().change_scene_to_packed(SECOND)
	if error != OK:
		push_error(error_string(error))


func _on_destroy() -> void:
	queue_free()


func _input(event: InputEvent) -> void:
	if event.is_action_pressed("sample_physical"):
		_physical_count += 1
