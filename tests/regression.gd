extends SceneTree

const Observer = preload("res://addons/godotestify/observation/observer.gd")
const Runner = preload("res://addons/godotestify/actions/action_runner.gd")
const Action = preload("res://addons/godotestify/actions/action_spec.gd")
const Logs = preload("res://addons/godotestify/diagnostics/log_buffer.gd")
const Condition = preload("res://addons/godotestify/expectations/condition_spec.gd")
const Evaluator = preload("res://addons/godotestify/expectations/evaluator.gd")
const Audit = preload("res://addons/godotestify/diagnostics/audit.gd")
const Registry = preload("res://addons/godotestify/diagnostics/state_registry.gd")
var failures: int = 0
var presses: int = 0


func _initialize() -> void:
	run.call_deferred()


func check(value: bool, test_name: String) -> void:
	print(("PASS " if value else "FAIL ") + test_name)
	if not value:
		failures += 1


func run() -> void:
	var scene: Control = Control.new()
	root.add_child(scene)
	current_scene = scene
	var panel: Panel = Panel.new()
	panel.size = Vector2(300, 200)
	scene.add_child(panel)
	var label: Label = Label.new()
	label.name = "NestedLabel"
	label.text = "Label"
	label.size = Vector2(80, 30)
	panel.add_child(label)
	var button: Button = Button.new()
	button.name = "NestedButton"
	button.position = Vector2(100, 0)
	button.size = Vector2(100, 40)
	panel.add_child(button)
	var background: CanvasLayer = CanvasLayer.new()
	background.layer = -5
	scene.add_child(background)
	var cover: Panel = Panel.new()
	cover.size = Vector2(400, 300)
	background.add_child(cover)
	await process_frame
	var observer: Observer = Observer.new(self)
	check(observer.resolve("NestedLabel")[0].blocked.is_empty(), "label_in_panel_not_blocked")
	check(observer.resolve("NestedButton")[0].blocked.is_empty(), "negative_layer_not_blocking")
	var runner: Runner = Runner.new(self, observer)
	var reason: String = await runner.execute(Action.new({"click": "NestedLabel"}), 0)
	check(not reason.is_empty(), "ignore_click_refused")
	background.queue_free()
	await process_frame
	reason = await runner.execute(Action.new({"click": "NestedLabel"}), 0)
	check(not reason.is_empty(), "ignore_click_without_blocker_refused")
	var layer: CanvasLayer = CanvasLayer.new()
	layer.offset = Vector2(400, 250)
	layer.scale = Vector2(1.5, 1.5)
	scene.add_child(layer)
	var shifted: Button = Button.new()
	shifted.name = "Shifted"
	shifted.size = Vector2(100, 40)
	layer.add_child(shifted)
	var connected: Error = shifted.pressed.connect(func() -> void: presses += 1)
	assert(connected == OK)
	await process_frame
	reason = await runner.execute(Action.new({"click": "Shifted"}), 0)
	check(reason.is_empty() and presses == 1, "offset_canvas_click")
	panel.focus_behavior_recursive = Control.FOCUS_BEHAVIOR_DISABLED
	shifted.grab_focus()
	reason = await runner.execute(Action.new({"focus": "NestedButton"}), 0)
	check(not reason.is_empty() and shifted.has_focus(), "inherited_focus_refused")
	panel.focus_behavior_recursive = Control.FOCUS_BEHAVIOR_INHERITED
	var child: Button = Button.new()
	button.add_child(child)
	var delegated: Error = button.focus_entered.connect(child.grab_focus, CONNECT_ONE_SHOT)
	assert(delegated == OK)
	reason = await runner.execute(Action.new({"focus": "NestedButton"}), 0)
	check(not reason.is_empty() and child.has_focus(), "delegated_focus_refused")
	child.queue_free()
	await check_touch(shifted)
	print("HOVERED ", root.gui_get_hovered_control())
	await check_text_overlap(scene, observer)
	var choices: OptionButton = OptionButton.new()
	choices.name = "Choices"
	choices.position = Vector2(700, 400)
	scene.add_child(choices)
	check(not "unchecked" in observer.resolve("Choices")[0].line(), "option_has_no_checked")
	var accessibility: Control = Control.new()
	accessibility.name = "AccessibilityOnly"
	accessibility.focus_mode = Control.FOCUS_ACCESSIBILITY
	scene.add_child(accessibility)
	check(observer.resolve("AccessibilityOnly").is_empty(), "accessibility_not_focusable")
	var underneath: Button = Button.new()
	underneath.name = "Underneath"
	underneath.position = Vector2(350, 0)
	underneath.size = Vector2(100, 40)
	scene.add_child(underneath)
	var ignored_parent: Panel = Panel.new()
	ignored_parent.position = underneath.position
	ignored_parent.size = underneath.size
	ignored_parent.mouse_behavior_recursive = Control.MOUSE_BEHAVIOR_DISABLED
	scene.add_child(ignored_parent)
	var ignored_child: Button = Button.new()
	ignored_child.size = underneath.size
	ignored_parent.add_child(ignored_child)
	await process_frame
	check(observer.resolve("Underneath")[0].blocked.is_empty(), "inherited_mouse_filter")
	var camera: Camera2D = Camera2D.new()
	scene.add_child(camera)
	camera.position = Vector2(200, 100)
	camera.force_update_scroll()
	var expected_center: Vector2 = button.get_global_transform_with_canvas() * (button.size / 2)
	check(
		observer.resolve("NestedButton")[0].rectangle.get_center().is_equal_approx(expected_center),
		"camera_position"
	)
	camera.queue_free()
	await process_frame
	var logs: Logs = Logs.new()
	OS.add_logger(logs)
	push_warning("regression warning")
	check(logs.error_count() == 0 and "WARNING:" in logs.tail(10, false), "warning_not_error")
	OS.remove_logger(logs)
	check_log_rollover(observer)
	var registry: Registry = Registry.new()
	registry.register_state("broken", broken_state)
	var values: Dictionary[String, Variant] = registry.snapshot()
	check(values.has("broken"), "state_error_returns")
	registry.register_state("broken", func() -> int: return 42)
	check(str(registry.snapshot()["broken"]) == "42", "state_error_recovery")
	label.text = "one\ntwo"
	label.size = Vector2(80, 60)
	var issues: Array[String] = Audit.new().inspect(observer)
	check(not "文字のはみ出し: NestedLabel" in issues, "multiline_measurement")
	var offscreen: ScrollContainer = ScrollContainer.new()
	offscreen.position = Vector2(0, 400)
	offscreen.size = Vector2(200, 100)
	scene.add_child(offscreen)
	var row: Label = Label.new()
	row.name = "OffscreenRow"
	row.text = "offscreen"
	row.position = Vector2(0, 300)
	offscreen.add_child(row)
	await process_frame
	issues = Audit.new().inspect(observer)
	check(not "OffscreenRow" in str(issues), "audit_scroll_hidden_row")
	var settings: LabelSettings = LabelSettings.new()
	settings.font_size = 80
	label.label_settings = settings
	label.clip_text = true
	label.text = "wide text"
	label.size = Vector2(100, 100)
	issues = Audit.new().inspect(observer)
	check("文字のはみ出し: " + observer.path(label) in issues, "audit_label_settings")
	quit(1 if failures else 0)


func check_log_rollover(observer: Observer) -> void:
	var logs: Logs = Logs.new()
	var evaluator: Evaluator = Evaluator.new(observer, Registry.new(), self)
	var conditions: Array[Condition] = [Condition.new({"kind": "noError"})]
	logs._log_message("old", true)
	for index: int in range(999):
		logs._log_message(str(index), false)
	var before: int = logs.error_count()
	# 古いエラーが新しいエラーで押し出され、残っているエラーの件数は変わらない。
	logs._log_message("new", true)
	check(logs.tail(1000, true) == "ERROR: new", "old_error_evicted")
	check(before == 1 and logs.error_count() == 2, "error_count_is_cumulative")
	check(evaluator.evaluate(conditions, "", logs, before).size() == 1, "no_error_detects_new")
	before = logs.error_count()
	for index: int in range(1000):
		logs._log_message(str(index), false)
	check(evaluator.evaluate(conditions, "", logs, before).is_empty(), "no_error_after_eviction")


func check_touch(button: Button) -> void:
	Input.emulate_mouse_from_touch = true
	var before: int = presses
	var center: Vector2 = button.get_global_transform_with_canvas() * (button.size / 2)
	for pressed: bool in [true, false]:
		var event: InputEventScreenTouch = InputEventScreenTouch.new()
		event.position = root.get_screen_transform() * center
		event.pressed = pressed
		Input.parse_input_event(event)
		Input.flush_buffered_events()
		await process_frame
	check(presses == before + 1, "touch_press")


func broken_state() -> int:
	var values: Array[int] = []
	return values[2]


## 枠だけが重なる文字は指摘せず、描かれる文字が重なったときに指摘する。
func check_text_overlap(scene: Control, observer: Observer) -> void:
	var labels: Array[Label] = []
	for alignment: HorizontalAlignment in [HORIZONTAL_ALIGNMENT_LEFT, HORIZONTAL_ALIGNMENT_RIGHT]:
		var label: Label = Label.new()
		label.name = "Aligned%d" % alignment
		label.text = "ABC"
		label.position = Vector2(20, 500)
		label.size = Vector2(300, 40)
		label.horizontal_alignment = alignment
		scene.add_child(label)
		labels.append(label)
	await process_frame
	check(count_overlaps(observer) == 0, "overlapping_boxes_with_separate_text")
	labels[1].horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	await process_frame
	check(count_overlaps(observer) == 1, "overlapping_text")
	for label: Label in labels:
		label.queue_free()
	await process_frame


func count_overlaps(observer: Observer) -> int:
	var count: int = 0
	for issue: String in Audit.new().inspect(observer):
		if "重なり" in issue and "Aligned" in issue:
			count += 1
	return count
