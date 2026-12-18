extends RefCounted

enum Kind {
	NONE,
	TEXT_VISIBLE,
	TEXT_ABSENT,
	EXISTS,
	ABSENT,
	ENABLED,
	DISABLED,
	FOCUSED,
	CHECKED,
	UNCHECKED,
	SCENE,
	STATE,
	CHANGED,
	NO_ERROR,
	AUDIT_CLEAN
}
enum Comparison { NONE, EQ, NE, LT, LE, GT, GE, CONTAINS }

var kind: Kind = Kind.NONE
var comparison: Comparison = Comparison.NONE
var target: String = ""
var text: String = ""
var key: String = ""
var expected_json: String = "null"
var description: String = ""


func _init(condition: Dictionary) -> void:
	kind = {
		"textVisible": Kind.TEXT_VISIBLE,
		"textAbsent": Kind.TEXT_ABSENT,
		"exists": Kind.EXISTS,
		"absent": Kind.ABSENT,
		"enabled": Kind.ENABLED,
		"disabled": Kind.DISABLED,
		"focused": Kind.FOCUSED,
		"checked": Kind.CHECKED,
		"unchecked": Kind.UNCHECKED,
		"scene": Kind.SCENE,
		"state": Kind.STATE,
		"changed": Kind.CHANGED,
		"noError": Kind.NO_ERROR,
		"auditClean": Kind.AUDIT_CLEAN
	}[condition.kind]
	target = condition.get("target", "")
	key = condition.get("key", "")
	if kind == Kind.STATE:
		expected_json = JSON.stringify(condition.value)
		comparison = {
			"eq": Comparison.EQ,
			"ne": Comparison.NE,
			"lt": Comparison.LT,
			"le": Comparison.LE,
			"gt": Comparison.GT,
			"ge": Comparison.GE,
			"contains": Comparison.CONTAINS
		}[condition.op]
	else:
		text = condition.get("value", "")
	description = JSON.stringify(condition)
