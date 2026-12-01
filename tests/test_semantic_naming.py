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
    assert "local instance = setmetatable({}, PlayerModule)" in result
    assert "instance.cameras =" in result
    assert "return instance" in result
    assert "function PlayerModule:GetCameras()" in result
    assert "return self.cameras" in result


def test_does_not_guess_names_without_full_class_pattern():
    source = "local _t0 = {}\\n_t0.value = 1\\nreturn _t0"
    assert infer_semantic_names(source, "PlayerModule.luau") == source


def test_raw_mode_preserves_original_names():
    assert infer_semantic_names(SAMPLE, "PlayerModule.luau", "raw") == SAMPLE


def test_invalid_filename_is_normalized_to_identifier():
    result = infer_semantic_names(SAMPLE, "123 Player-Module.luau")
    assert "local Module_123_Player_Module = {}" in result
