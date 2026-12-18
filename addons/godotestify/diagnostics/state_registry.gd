extends RefCounted

var _callbacks: Dictionary[String, Callable] = {}


func register_state(key: String, callback: Callable) -> void:
	_callbacks[key] = callback


func snapshot() -> Dictionary[String, Variant]:
	var values: Dictionary[String, Variant] = {}
	for key: String in _callbacks.keys():
		var callback: Callable = _callbacks[key]
		if not callback.is_valid():
			var removed: bool = _callbacks.erase(key)
			assert(removed)
			continue
		values[key] = callback.call()
	return values
