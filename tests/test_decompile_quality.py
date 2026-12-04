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


CAMERA_UI_BAD = '''local v1, v5, v6
local v2 = "StarterGui"
if "StarterGui" < v3.StarterGui then
    local GetService2 = v3.StarterGui
    v2 = "StarterGui"
    local function setCameraModeToastEnabled(arg1)
    end
end
local GetService3 = v3.StarterGui
local function setCameraModeToastOpen(arg1)
    arg1[arg1] = v1
    arg1 = arg1(arg1[assert], arg1, v3, tbl, v5, v6)
    local SetCore = v1.SetCore
    SetCore = {
        Title = "Camera Control Enabled",
        Text = "Right click to toggle",
        Duration = 3
    } or SetCore
end
return v2
'''

CAMERA_UI_LOST_CALLS = '''local StarterGui = game:GetService("StarterGui")
local v2 = false
return {
    setCameraModeToastEnabled = function(arg1)
        if not arg1 then
            if not v2 then
                return
            end
        end
        v2 = v2 or true
        if arg1 then
            local setCameraModeToastOpen2 = tbl.setCameraModeToastOpen
            return
        else
            local setCameraModeToastOpen3 = tbl.setCameraModeToastOpen
        end
    end,
    setCameraModeToastOpen = function(arg1)
        assert(v2)
    end
}
'''

CAMERA_TOGGLE_BAD = '''-- luau-decompiler - github.com/PumbaaDev/luau-decompiler
-- Luau Decompiler v0.2.0
-- Opcode remapping applied (53 opcodes detected)
-- opmap evidence: 28/48 opcode bytes used by this chunk were pinned by detectors
-- NOTE: this chunk exercises only 48 of ~84 opcodes; treat the mapping as provisional
local GetService4, WaitForChild2, WaitForChild3
local GetService = game.GetService
local GetService2
if v2 then
    GetService2 = GetService
else
    GetService2 = game
end
local GetService2, WaitForChild = ...
if v2 then
    GetService4, WaitForChild2 = ...
end
local import
if v3 then
    import = require
end
import.setCameraModeToastEnabled = v8
return tick,,
'''


def test_flags_camera_ui_output_with_undefined_variables():
    quality = assess_source_quality(CAMERA_UI_BAD)
    assert quality.undeclared_names >= 2  # v3 and tbl are never defined
    assert is_suspicious_source(CAMERA_UI_BAD)


def test_flags_undefined_variable_even_without_other_damage():
    quality = assess_source_quality(CAMERA_UI_LOST_CALLS)
    assert quality.undeclared_names == 1  # tbl
    assert "variables are used but never defined" in quality.warnings
    assert is_suspicious_source(CAMERA_UI_LOST_CALLS)


def test_flags_camera_toggle_output_with_syntax_error_and_guessed_opcodes():
    quality = assess_source_quality(CAMERA_TOGGLE_BAD)
    assert quality.syntax_errors >= 1
    assert quality.undeclared_names >= 3  # v2, v3, v8
    assert quality.provisional_opcode_map
    assert is_suspicious_source(CAMERA_TOGGLE_BAD)


def test_provisional_opcode_map_alone_is_not_rejected_but_raises_score():
    clean = "local v1 = 1\nprint(v1)\n"
    noted = "-- treat the mapping as provisional\n" + clean
    assert not is_suspicious_source(noted)
    assert assess_source_quality(noted).score > assess_source_quality(clean).score


def test_declared_generated_names_are_fine():
    source = """
local v1, v2 = 1, 2
local function run(arg1, v3)
    for v4 = 1, 3 do
        print(v1 + v2 + v3 + v4 + arg1)
    end
    for tbl, v5 in pairs({}) do
        print(tbl, v5)
    end
end
run(1, 2)
"""
    quality = assess_source_quality(source)
    assert quality.undeclared_names == 0
    assert not is_suspicious_source(source)


def test_names_inside_strings_comments_and_members_are_ignored():
    source = '''
local a = "uses v9 and tbl here, -- not a comment"
-- v10 only appears in a comment
--[[ tbl2 and v11 in a block comment ]]
local obj = {}
print(obj.v12, obj:arg3(), a)
'''
    quality = assess_source_quality(source)
    assert quality.undeclared_names == 0
    assert not is_suspicious_source(source)


def test_trailing_comma_in_table_constructor_is_valid():
    source = 'local t = {\n  a = 1,\n  b = 2,\n}\nprint(t)\n'
    assert assess_source_quality(source).syntax_errors == 0
    assert not is_suspicious_source(source)


def test_dangling_comma_before_end_is_flagged():
    source = "local function f()\n  return 1,\nend\n"
    assert assess_source_quality(source).syntax_errors == 1
    assert is_suspicious_source(source)
