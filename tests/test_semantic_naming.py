from engines.semantic_naming import infer_semantic_names


SAMPLE = """local _t0 = {}
_t0.__index = _t0
function _t0.new()
    local _v0 = setmetatable({}, _t0)
    _v0.cameras = require(script:WaitForChild("CameraModule"))
    _v0.controls = require(script:WaitForChild("ControlModule"))
    return _v0
end
function _t0:GetCameras()
    return self.cameras
end
function _t0:GetControls()
    return self.controls
end
return _t0.new()
"""


def test_infers_module_and_constructor_receiver_from_class_pattern():
    result = infer_semantic_names(SAMPLE, "PlayerModule.luau")
    assert "local PlayerModule = {}" in result
    assert "PlayerModule.__index = PlayerModule" in result
    assert "function PlayerModule.new()" in result
    assert "local self = setmetatable({}, PlayerModule)" in result
    assert "self.cameras =" in result
    assert "return self" in result
    assert "function PlayerModule:GetCameras()" in result
    assert "return self.cameras" in result


def test_does_not_guess_names_without_full_class_pattern():
    source = "local _t0 = {}\n_t0.value = 1\nreturn _t0"
    assert infer_semantic_names(source, "PlayerModule.luau") == source


def test_raw_mode_preserves_original_names():
    assert infer_semantic_names(SAMPLE, "PlayerModule.luau", "raw") == SAMPLE


def test_invalid_filename_is_normalized_to_identifier():
    result = infer_semantic_names(SAMPLE, "123 Player-Module.luau")
    assert "local Module_123_Player_Module = {}" in result



COMMON_UTILS = """-- Script Path: game:GetService("StarterPlayer").PlayerModule.CommonUtils
local _t0 = {
  _mocks = {},
}
function _t0:mock(_p0)
  _t0._mocks[self] = _p0
end
function _t0:get()
  if _t0._mocks[self] then
    return require(_t0._mocks[self])
  end
  if script.FindFirstChild then
    return require(script:FindFirstChild(self))
  end
  assert(false, "Util does not exist: " .. self)
end
return _t0
"""


def test_uses_script_path_to_name_returned_module_table():
    result = infer_semantic_names(COMMON_UTILS)
    assert "local CommonUtils = {" in result
    assert "function CommonUtils:mock(mockModule)" in result
    assert "CommonUtils._mocks[self] = mockModule" in result
    assert "function CommonUtils:get()" in result
    assert "require(CommonUtils._mocks[self])" in result
    assert "return CommonUtils" in result
    assert "_t0" not in result
    assert "_p0" not in result


def test_script_path_renaming_does_not_change_strings_or_header_comment():
    result = infer_semantic_names(COMMON_UTILS)
    assert '-- Script Path: game:GetService("StarterPlayer").PlayerModule.CommonUtils' in result
    assert '"Util does not exist: "' in result


def test_does_not_rename_unreturned_temporary_table_from_path_alone():
    source = """-- Script Path: game:GetService("StarterPlayer").PlayerModule.CommonUtils
local _t0 = {}
function _t0:run()
    return true
end
print(_t0)
"""
    assert infer_semantic_names(source) == source


def test_does_not_guess_mock_parameter_without_mock_registry_assignment():
    source = """-- Script Path: game:GetService("StarterPlayer").PlayerModule.CommonUtils
local _t0 = {}
function _t0:mock(_p0)
    print(_p0)
end
return _t0
"""
    result = infer_semantic_names(source)
    assert "local CommonUtils = {}" in result
    assert "function CommonUtils:mock(_p0)" in result



ENGINE_INTERFACE = """-- Script Path: game:GetService("StarterPlayer").PlayerModule.EngineInterface
local _v0 = game:GetService("Players")
require(script.Parent.Types)
return {update = function(_p0)
  local _v1 = _p0.engineInterface
  local _v2 = _v0.LocalPlayer
  local _v3
  if _v2 then
    _v3 = _v2.Character
  else
    _v3 = nil
  end
  local _v4
  if _v3 then
    _v4 = _v3.FindFirstChildOfClass
  else
    _v4 = nil
  end
  if not (_v2 == _v1.player and _v3 == _v1.character and _v4 == _v1.humanoid) then
    _v1.player = _v2
    _v1.character = _v3
    _v1.humanoid = _v4
    _v1.characterChanged = true
  end
end, cleanDirty = function(_p0)
  _p0.engineInterface.characterChanged = false
end}
"""


def test_engine_interface_infers_service_aliases_and_callback_state():
    result = infer_semantic_names(ENGINE_INTERFACE)
    assert 'local Players = game:GetService("Players")' in result
    assert "local engineInterface = state.engineInterface" in result
    assert "local localPlayer = Players.LocalPlayer" in result
    assert "local character" in result
    assert "local findFirstChildOfClass" in result
    assert "function(state)" in result
    assert "state.engineInterface.characterChanged = false" in result
    assert "_v0" not in result
    assert "_v1" not in result
    assert "_v2" not in result
    assert "_v3" not in result
    assert "_v4" not in result
    assert "_p0" not in result


def test_engine_interface_naming_does_not_change_strings_comments_or_raw_mode():
    result = infer_semantic_names(ENGINE_INTERFACE)
    assert '-- Script Path: game:GetService("StarterPlayer").PlayerModule.EngineInterface' in result
    assert 'require(script.Parent.Types)' in result
    assert infer_semantic_names(ENGINE_INTERFACE, mode="raw") == ENGINE_INTERFACE


def test_alias_naming_does_not_overwrite_existing_semantic_locals():
    source = """-- Script Path: game:GetService("StarterPlayer").PlayerModule.EngineInterface
local Players = {}
local _v0 = game:GetService("Players")
return _v0
"""
    result = infer_semantic_names(source)
    assert "local Players = {}" in result
    assert 'local _v0 = game:GetService("Players")' in result
