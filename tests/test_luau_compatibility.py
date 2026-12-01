from engines.luau_compatibility import analyze_luau_compatibility


def test_compatibility_preflight_flags_control_flow_and_tables():
    report = analyze_luau_compatibility(
        'local values = {1, 2}\nif values[1] then print(values[1]) end'
    )
    ids = {item["id"] for item in report["likelyUnsupportedFeatures"]}
    assert report["status"] == "likely_unsupported"
    assert "control_flow_if" in ids
    assert "table_constructors" in ids
    assert "table_indexing" in ids


def test_compatibility_preflight_does_not_flag_keywords_inside_strings_or_comments():
    report = analyze_luau_compatibility(
        'local message = "if function { table" -- while true do\nprint(message)'
    )
    assert report["status"] == "within_known_subset"
    assert report["likelyUnsupportedFeatures"] == []


def test_compatibility_preflight_flags_property_assignment_and_types():
    report = analyze_luau_compatibility("part.Name = 'x'\nlocal count: number = 3")
    ids = {item["id"] for item in report["likelyUnsupportedFeatures"]}
    assert "property_assignment" in ids
    assert "type_annotations" in ids
