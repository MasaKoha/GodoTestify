extends RefCounted

const Observer = preload("../observation/observer.gd")
const Element = preload("../observation/element.gd")


func inspect(observer: Observer) -> Array[String]:
	var issues: Array[String] = []
	var labels: Array[Element] = []
	for element: Element in observer.elements():
		if element.clipped and not _in_scroll(element.control):
			issues.append("画面外または切り抜き: " + element.path)
		if element.control is Label and not element.clipped and element.blocked.is_empty():
			var label: Label = element.control
			var measured: Vector2 = _measure(label)
			if (
				measured.y > label.size.y + 1
				or (
					measured.x > label.size.x + 1 and label.autowrap_mode == TextServer.AUTOWRAP_OFF
				)
			):
				issues.append("文字のはみ出し: " + element.path)
			labels.append(element)
	for first: int in labels.size():
		for second: int in range(first + 1, labels.size()):
			if labels[first].control.get_window() != labels[second].control.get_window():
				continue
			var overlap: Rect2 = _text_rect(labels[first]).intersection(_text_rect(labels[second]))
			if overlap.size.x > 1 and overlap.size.y > 1:
				issues.append("文字の重なり: %s / %s" % [labels[first].path, labels[second].path])
	return issues


func _measure(label: Label) -> Vector2:
	var width: float = label.size.x if label.autowrap_mode != TextServer.AUTOWRAP_OFF else -1.0
	return _font(label).get_multiline_string_size(
		label.text, label.horizontal_alignment, width, _font_size(label)
	)


func _font(label: Label) -> Font:
	if label.label_settings != null and label.label_settings.font != null:
		return label.label_settings.font
	return label.get_theme_font("font")


func _font_size(label: Label) -> int:
	if label.label_settings != null:
		return label.label_settings.font_size
	return label.get_theme_font_size("font_size")


func _in_scroll(control: Control) -> bool:
	var ancestor: Node = control.get_parent()
	while ancestor != null:
		if ancestor is ScrollContainer:
			return true
		ancestor = ancestor.get_parent()
	return false


## ラベルの枠は文字より広いことが多いので、文字が描かれる範囲だけを比べる。
func _text_rect(element: Element) -> Rect2:
	var label: Label = element.control
	var measured: Vector2 = _measure(label).min(label.size)
	var space: Vector2 = label.size - measured
	var offset: Vector2 = Vector2.ZERO
	match label.horizontal_alignment:
		HORIZONTAL_ALIGNMENT_CENTER:
			offset.x = space.x / 2
		HORIZONTAL_ALIGNMENT_RIGHT:
			offset.x = space.x
	match label.vertical_alignment:
		VERTICAL_ALIGNMENT_CENTER:
			offset.y = space.y / 2
		VERTICAL_ALIGNMENT_BOTTOM:
			offset.y = space.y
	# 行の高さには上下の余白が含まれる。詰めた行を重なりと数えないよう、文字の大きさまで狭める。
	var font_size: int = _font_size(label)
	var line_height: float = _font(label).get_height(font_size)
	var margin: float = clampf((line_height - font_size) / 2, 0, measured.y / 2)
	var drawn: Rect2 = Rect2(offset, measured).grow_individual(0, -margin, 0, -margin)
	var rectangle: Rect2 = label.get_global_transform_with_canvas() * drawn
	rectangle = rectangle.intersection(element.control.get_viewport().get_visible_rect())
	var ancestor: Node = element.control.get_parent()
	while ancestor != null:
		if ancestor is Control:
			var parent: Control = ancestor
			if parent.clip_contents:
				rectangle = rectangle.intersection(
					parent.get_global_transform_with_canvas() * Rect2(Vector2.ZERO, parent.size)
				)
		ancestor = ancestor.get_parent()
	return rectangle
