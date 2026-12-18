extends RefCounted

const Element = preload("element.gd")
var _tree: SceneTree


func _init(tree: SceneTree) -> void:
	_tree = tree


func path(control: Control) -> String:
	if _tree.current_scene != null and _tree.current_scene.is_ancestor_of(control):
		return str(_tree.current_scene.get_path_to(control))
	return str(control.get_path())


func elements(include_hidden: bool = false) -> Array[Element]:
	var result: Array[Element] = []
	_collect(_tree.root, include_hidden, result)
	return result


func _collect(node: Node, include_hidden: bool, result: Array[Element]) -> void:
	if node is Control:
		var control: Control = node
		var label: String = _text(control)
		if (include_hidden or control.is_visible_in_tree()) and _observable(control, label):
			var element: Element = Element.new(control, path(control), label)
			element.clipped = _clipped(control)
			element.blocked = _blocked(control)
			result.append(element)
	for child: Node in node.get_children():
		_collect(child, include_hidden, result)


func _observable(control: Control, label: String) -> bool:
	return (
		not label.is_empty()
		or control is BaseButton
		or control is LineEdit
		or control is TextEdit
		or control is Range
		or control is ItemList
		or control is TabBar
		or control.focus_mode in [Control.FOCUS_CLICK, Control.FOCUS_ALL]
	)


func _text(control: Control) -> String:
	if control is LineEdit:
		var field: LineEdit = control
		return "" if field.secret else field.text
	if control is TextEdit:
		var field: TextEdit = control
		return field.text
	if control is Label:
		var label: Label = control
		return label.text
	if control is Button:
		var button: Button = control
		return button.text
	if control is RichTextLabel:
		var label: RichTextLabel = control
		return label.get_parsed_text()
	if control is ItemList:
		var list: ItemList = control
		var labels: Array[String] = []
		for index: int in list.item_count:
			labels.append(list.get_item_text(index))
		return " | ".join(labels)
	if control is TabBar:
		var tabs: TabBar = control
		var titles: Array[String] = []
		for index: int in tabs.tab_count:
			titles.append(tabs.get_tab_title(index))
		return " | ".join(titles)
	return control.accessibility_name


func _clipped(control: Control) -> bool:
	var center: Vector2 = control.get_global_transform_with_canvas() * (control.size / 2)
	if not control.get_viewport().get_visible_rect().has_point(center):
		return true
	var ancestor: Node = control.get_parent()
	while ancestor != null:
		if ancestor is Control:
			var parent_control: Control = ancestor
			if parent_control.clip_contents and not _contains(parent_control, center):
				return true
		ancestor = ancestor.get_parent()
	return false


func _blocked(control: Control) -> String:
	var window: Window = control.get_window()
	var modal: Window = _modal(_tree.root)
	if modal != null and modal != window:
		return str(modal.get_path())
	var hit: Control = _hit(window, control.get_global_transform_with_canvas() * (control.size / 2))
	if (
		hit != null
		and hit != control
		and not control.is_ancestor_of(hit)
		and _in_front(hit, control)
	):
		return path(hit)
	return ""


func _modal(node: Node) -> Window:
	for child: Node in node.get_children():
		var nested: Window = _modal(child)
		if nested != null:
			return nested
	if node is Window:
		var window: Window = node
		if window != _tree.root and window.visible and window.exclusive:
			return window
	return null


func _contains(control: Control, point: Vector2) -> bool:
	return Rect2(Vector2.ZERO, control.size).has_point(
		control.get_global_transform_with_canvas().affine_inverse() * point
	)


func _layer(control: Control) -> int:
	var layer: CanvasLayer = control.get_canvas_layer_node()
	return layer.layer if layer != null else 0


func _in_front(first: Control, second: Control) -> bool:
	if _layer(first) != _layer(second):
		return _layer(first) > _layer(second)
	return first.is_greater_than(second)


func _hit(node: Node, point: Vector2) -> Control:
	var best: Control = null
	if node is Control:
		var control: Control = node
		if not control.is_visible_in_tree():
			return null
		if control.clip_contents and not _contains(control, point):
			return null
		if (
			control.get_mouse_filter_with_override() != Control.MOUSE_FILTER_IGNORE
			and _contains(control, point)
		):
			best = control
	for child: Node in node.get_children():
		if child is Window:
			continue
		var candidate: Control = _hit(child, point)
		if candidate != null and (best == null or _in_front(candidate, best)):
			best = candidate
	return best


func resolve(target: String, include_hidden: bool = true) -> Array[Element]:
	var exact: Array[Element] = []
	var partial: Array[Element] = []
	for element: Element in elements(include_hidden):
		if target.begins_with("label:"):
			var label: String = target.substr(6)
			if element.text == label:
				exact.append(element)
			elif label in element.text:
				partial.append(element)
		elif element.path == target:
			exact.append(element)
		elif element.path.ends_with("/" + target):
			partial.append(element)
	return exact if not exact.is_empty() else partial


func describe(include_hidden: bool = false, geometry: bool = false) -> String:
	var scene: String = str(_tree.current_scene.name) if _tree.current_scene != null else ""
	var focused: Control = _tree.root.gui_get_focus_owner()
	var size: Vector2 = _tree.root.get_visible_rect().size
	var lines: Array[String] = [
		(
			"scene=%s size=%dx%d focus=%s"
			% [scene, size.x, size.y, path(focused) if focused != null else ""]
		)
	]
	for element: Element in elements(include_hidden):
		lines.append(element.line() + (str(element.rectangle) if geometry else ""))
	return "\n".join(lines)
