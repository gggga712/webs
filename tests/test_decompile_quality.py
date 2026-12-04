from engines.decompile_quality import assess_source_quality, is_suspicious_source


DEGRADED_SERVER_AUTHORITY = """
local _t0 = {}
_t0.__index = _t0
local _v0 = require(script.Parent:WaitForChild("ControlModule"))
local _v1 = game:GetService("Players")
local _v2 = game:GetService("RunService")
function _t0.PredictLocalHumanoid()
  local function _f0(_p0)
    local _v0 = _p0.WaitForChild
    local _v1 = _v2
  end
  if _v1.LocalPlayer.Character then
    local _v0 = _v1.LocalPlayer.Character.WaitForChild
    local _v3 = _v2
    return
  end
  local _v4 = _v1.LocalPlayer.CharacterAdded
end
function _t0:initialize()
  self.isServerAuthority = false
end
return _t0
"""


def test_detects_degraded_server_authority_example():
    quality = assess_source_quality(DEGRADED_SERVER_AUTHORITY)
    assert quality.stub_functions >= 1
    assert is_suspicious_source(DEGRADED_SERVER_AUTHORITY)


def test_does_not_reject_normal_function_with_calls_and_returns():
    source = """
function Module:initialize()
    local player = game:GetService("Players").LocalPlayer
    self.character = player.CharacterAdded:Wait()
    return self.character
end
"""
    quality = assess_source_quality(source)
    assert quality.stub_functions == 0
    assert not is_suspicious_source(source)


def test_empty_control_flow_is_flagged():
    assert is_suspicious_source("if ready then end")


def test_detects_stub_in_global_function():
    source = """
function run()
    local _v0 = x
    local _v1 = y
end
"""
    assert assess_source_quality(source).stub_functions == 1
    assert is_suspicious_source(source)


def test_detects_stub_in_method_function():
    source = """
function Module:run()
    local _v0 = x
    local _v1 = y
end
"""
    assert assess_source_quality(source).stub_functions == 1
    assert is_suspicious_source(source)


def test_detects_nested_stub_inside_normal_function():
    source = """
function Module:run()
    print("ok")
    local function _f0()
        local _v0 = x
        local _v1 = y
    end
    return 1
end
"""
    assert assess_source_quality(source).stub_functions == 1
    assert is_suspicious_source(source)


def test_global_function_with_real_work_is_not_a_stub():
    source = """
function helper(a)
    local _v0 = a
    local _v1 = a + 1
    print(_v0, _v1)
    return _v1
end
"""
    assert assess_source_quality(source).stub_functions == 0
    assert not is_suspicious_source(source)
