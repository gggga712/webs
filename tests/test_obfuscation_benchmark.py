from engines import obfuscation_benchmark


def test_source_signals_find_visible_literals_and_identifiers():
    report = obfuscation_benchmark._source_signals(
        'local SecretName = "visible-secret"\nreturn SecretName',
        'local SecretName = "visible-secret"'
    )
    assert report["visibleStringLiterals"] == ["visible-secret"]
    assert "SecretName" in report["visibleSourceIdentifiers"]
    assert report["sourceTextVisible"] is False


def test_benchmark_builds_all_level_and_antitamper_combinations(monkeypatch):
    calls = []

    def fake_obfuscate(source, *, filename, level, anti_tamper):
        calls.append((level, anti_tamper))
        guard = ""
        if level >= 2 or anti_tamper:
            guard += "seen[v] #O~=22 "
        if level >= 3 or anti_tamper:
            guard += "Xynx integrity check failed #B~= "
        if level >= 4:
            guard += "type(getfenv) "
        return "-- ReleaseLuau VM v1\nlocal B={} local O={} " + guard, f"build-{level}-{anti_tamper}"

    monkeypatch.setattr(obfuscation_benchmark, "obfuscate_luau_source", fake_obfuscate)
    report = obfuscation_benchmark.run_obfuscation_benchmark('print("hello")')

    assert len(report["results"]) == 8
    assert calls == [(level, anti) for level in range(1, 5) for anti in (False, True)]
    assert report["dynamicAnalysis"]["status"] == "not_run"
    assert report["results"][0]["integrity"]["opcodeMapGuard"] is False
    assert report["results"][1]["integrity"]["bytecodeChecksum"] is True
