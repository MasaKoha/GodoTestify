extends Control

const Agent = preload("res://addons/godotestify/godotestify.gd")


func _ready() -> void:
	for child: Node in get_tree().root.get_children():
		if child is Agent:
			var agent: Agent = child
			agent.register_state("broken", broken_state)


func broken_state() -> int:
	var values: Array[int] = []
	return values[2]
