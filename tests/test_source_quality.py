from engines.source_quality import score_luau_source


SKELETAL_DECOMPILE = """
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
  self.isServerAuthority = _v7
end
function _t0.Initialize()
  if not _v6 then
    if _v2.IsClient then
      local _v1 = _t0
    end
  end
  if not _v5.data.inputsSetupComplete then
    if _v2.IsServer then
      local _v3 = _v5.subscribe
    end
  end
  local _v4 = _v0
  _v7 = true
end
return _t0
"""


RICH_DECOMPILE = """
local ServerAuthority = {}
ServerAuthority.__index = ServerAuthority

local ControlModule = require(script.Parent:WaitForChild("ControlModule"))
local Players = game:GetService("Players")
local RunService = game:GetService("RunService")
local CommonUtils = require(script.Parent:WaitForChild("CommonUtils"))
local FlagUtil = CommonUtils.get("FlagUtil")
local PlayerModuleEventBus = CommonUtils.get("PlayerModuleEventBus")
local disablePrediction = FlagUtil.getUserFlag("UserDisableForceLocalHumanoidPrediction")
local isServerAuthority = false

function ServerAuthority.PredictLocalHumanoid()
    local function onCharacter(character)
        local humanoid = character:WaitForChild("Humanoid")
        if RunService:IsClient() and humanoid then
            humanoid:ChangeState(Enum.HumanoidStateType.Running)
        end
    end
    local player = Players.LocalPlayer
    if player.Character then
        onCharacter(player.Character)
    else
        player.CharacterAdded:Connect(onCharacter)
    end
end

function ServerAuthority:initialize()
    self.isServerAuthority = isServerAuthority
end

function ServerAuthority.Initialize()
    if not disablePrediction and RunService:IsClient() then
        ServerAuthority.PredictLocalHumanoid()
    end
    if not PlayerModuleEventBus.data.inputsSetupComplete and RunService:IsServer() then
        PlayerModuleEventBus.subscribe("InputsSetupComplete", function()
            isServerAuthority = true
        end)
    end
    isServerAuthority = true
end

return ServerAuthority
"""


def test_richer_candidate_scores_higher_than_register_skeleton():
    weak = score_luau_source(SKELETAL_DECOMPILE)
    strong = score_luau_source(RICH_DECOMPILE)
    assert weak["temporaryIdentifierRatioPercent"] > strong["temporaryIdentifierRatioPercent"]
    assert strong["score"] > weak["score"]
