extends RefCounted

const Action = preload("action_spec.gd")
const Observer = preload("../observation/observer.gd")
const Element = preload("../observation/element.gd")
const Sender = preload("input_sender.gd")
var _tree: SceneTree
var _observer: Observer
var _sender: Sender = Sender.new()


func _init(tree: SceneTree, observer: Observer) -> void:
	_tree = tree
	_observer = observer


func execute(action: Action, timeout: int) -> String:
	match action.kind:
		Action.Kind.KEY:
			_sender.key(_tree.root, action.chord)
			return ""
		Action.Kind.INPUT:
			_sender.action(_tree.root, action.input_name, true)
			await _tree.create_timer(float(action.duration) / 1000, true, false, true).timeout
			_sender.action(_tree.root, action.input_name, false)
			return ""
		Action.Kind.POINT:
			_sender.mouse(_tree.root, action.point)
			return ""
		Action.Kind.DRAG:
			return await _drag(action, timeout)
	var target: String = action.target

	var deadline: int = Time.get_ticks_msec() + timeout
	while true:
		var matches: Array[Element] = _observer.resolve(target)
		if matches.size() > 1:
			var paths: Array[String] = []
			for element: Element in matches:
				paths.append(element.path)
			return "複数の候補: " + str(paths)
		var reason: String = "対象がありません: " + target
		if matches.size() == 1:
			var element: Element = matches[0]
			if action.kind == Action.Kind.SCROLL_TO:
				var ancestor: Node = element.control.get_parent()
				while ancestor != null:
					if ancestor is ScrollContainer:
						var scroll: ScrollContainer = ancestor
						scroll.ensure_control_visible(element.control)
					ancestor = ancestor.get_parent()
				return ""
			reason = element.reason()
			if reason.is_empty():
				return _apply(action, element.control)
		if Time.get_ticks_msec() >= deadline:
			return reason
		await _tree.process_frame

	return "対象の準備待ちを終了しました"


func _apply(action: Action, control: Control) -> String:
	var viewport: Viewport = control.get_viewport()
	var center: Vector2 = control.get_global_transform_with_canvas() * (control.size / 2)
	if action.kind in [Action.Kind.CLICK, Action.Kind.HOVER, Action.Kind.SCROLL]:
		_sender.hover(viewport, center)
		var hovered: Control = viewport.gui_get_hovered_control()
		if (
			control.get_mouse_filter_with_override() == Control.MOUSE_FILTER_IGNORE
			or hovered == null
			or (hovered != control and not control.is_ancestor_of(hovered))
		):
			return "ポインターの対象が違います: " + (_observer.path(hovered) if hovered != null else "なし")
	match action.kind:
		Action.Kind.CLICK:
			_sender.mouse(viewport, center, action.button, action.double_click)
		Action.Kind.HOVER:
			_sender.hover(viewport, center)
		Action.Kind.FOCUS:
			if (
				control.get_focus_mode_with_override()
				not in [Control.FOCUS_CLICK, Control.FOCUS_ALL]
			):
				return "フォーカスを受けない要素です"
			control.grab_focus()
			if viewport.gui_get_focus_owner() != control:
				return "フォーカスを移せませんでした"
		Action.Kind.TEXT:
			var value: String = action.text
			if control is LineEdit:
				var field: LineEdit = control
				if not field.editable:
					return "入力欄は読み取り専用です"
				field.grab_focus()
				field.text = field.text + value if action.append else value
				field.text_changed.emit(field.text)
			elif control is TextEdit:
				var field: TextEdit = control
				if not field.editable:
					return "入力欄は読み取り専用です"
				field.grab_focus()
				field.text = field.text + value if action.append else value
			else:
				return "text の候補型: LineEdit TextEdit"
		Action.Kind.SET:
			if not control is Range:
				return "set の候補型: Range"
			var range_control: Range = control
			range_control.value = action.value
		Action.Kind.SCROLL:
			for index: int in absi(action.scroll_count):
				_sender.mouse(
					viewport,
					center,
					MOUSE_BUTTON_WHEEL_DOWN if action.scroll_count > 0 else MOUSE_BUTTON_WHEEL_UP
				)
		Action.Kind.SELECT:
			return _select(control, action.item)
	return ""


func _select(control: Control, item: String) -> String:
	var matches: Array[int] = []
	if control is OptionButton:
		var choices: OptionButton = control
		for index: int in choices.item_count:
			if choices.get_item_text(index) == item:
				matches.append(index)
	elif control is ItemList:
		var list: ItemList = control
		for index: int in list.item_count:
			if list.get_item_text(index) == item:
				matches.append(index)
	elif control is TabBar:
		var tabs: TabBar = control
		for index: int in tabs.tab_count:
			if tabs.get_tab_title(index) == item:
				matches.append(index)
	else:
		return "select の候補型: OptionButton ItemList TabBar"
	if matches.size() != 1:
		return "item が一意に決まりません: " + item
	var selected: int = matches[0]
	if control is OptionButton:
		var choices: OptionButton = control
		if choices.is_item_disabled(selected):
			return "item は disabled です"
		choices.select(selected)
		choices.item_selected.emit(selected)
	elif control is ItemList:
		var list: ItemList = control
		if list.is_item_disabled(selected) or not list.is_item_selectable(selected):
			return "item は選べません"
		list.select(selected)
		list.item_selected.emit(selected)
	else:
		var tabs: TabBar = control
		if tabs.is_tab_disabled(selected) or tabs.is_tab_hidden(selected):
			return "tab は選べません"
		tabs.current_tab = selected
	return ""


func _endpoint(target: String, point: Vector2) -> Vector2:
	if target.is_empty():
		return point
	var matches: Array[Element] = _observer.resolve(target)
	if matches.size() != 1 or not matches[0].reason().is_empty():
		return Vector2.INF
	return matches[0].rectangle.get_center()


func _drag(action: Action, timeout: int) -> String:
	var start: Vector2 = _endpoint(action.from_target, action.from_point)
	var finish: Vector2 = _endpoint(action.to_target, action.to_point)
	var deadline: int = Time.get_ticks_msec() + timeout
	while not start.is_finite() or not finish.is_finite():
		for target: String in [action.from_target, action.to_target]:
			var matches: Array[Element] = _observer.resolve(target) if not target.is_empty() else []
			if matches.size() > 1:
				var paths: Array[String] = []
				for element: Element in matches:
					paths.append(element.path)
				return "drag の端点に複数の候補: " + str(paths)
		if Time.get_ticks_msec() >= deadline:
			return "drag の端点が一意で操作可能な要素に決まりません (hidden/disabled/clipped/blocked)"
		await _tree.process_frame
		start = _endpoint(action.from_target, action.from_point)
		finish = _endpoint(action.to_target, action.to_point)
	var viewport: Viewport = _tree.root
	_sender.hover(viewport, start)
	var event: InputEventMouseButton = InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.position = start
	event.pressed = true
	viewport.push_input(event, true)
	var began: int = Time.get_ticks_msec()
	var duration: int = maxi(1, action.duration)
	while Time.get_ticks_msec() - began < duration:
		_sender.hover(
			viewport,
			start.lerp(finish, minf(1, float(Time.get_ticks_msec() - began) / duration)),
			true
		)
		await _tree.process_frame
	_sender.hover(viewport, finish, true)
	event = InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.position = finish
	event.pressed = false
	viewport.push_input(event, true)
	return ""
