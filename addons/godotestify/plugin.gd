@tool
extends EditorPlugin


func _enable_plugin() -> void:
	add_autoload_singleton("GodoTestify", "res://addons/godotestify/godotestify.gd")


func _disable_plugin() -> void:
	remove_autoload_singleton("GodoTestify")
