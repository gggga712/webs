"""
Offline name cleaner / renamer for decompiled Luau output.
Expanded with heuristics inspired by BetterDecompiler (officialmelon).
Works on text without any AI.
"""

from __future__ import annotations

import re
from typing import Dict, List, Set, Tuple


# Machine-generated name patterns (from BetterDecompiler)
GENERATED_PATTERNS = [
    re.compile(r"(?i)^(?:v|u|p|a|r|l|var|arg|args|upv|upval|upvalue|param|slot|reg|loc|local|val|tbl|func|fn)_?\d+$"),
    re.compile(r"^l_[A-Za-z_][A-Za-z0-9_]*_\d+$"),  # l_Players_0
    re.compile(r"^[A-Z]\d+_\d+$"),                   # L0_1
    re.compile(r"^(?:[vupal]_)+\d+$"),               # v_u_1
    re.compile(r"^_\d+$"),
]

L_NAME_RE = re.compile(r"^l_([A-Za-z_][A-Za-z0-9_]*)_\d+$")

# Roblox services
SERVICE_MAP = {
    "Players": "Players", "Workspace": "Workspace", "ReplicatedStorage": "ReplicatedStorage",
    "ServerStorage": "ServerStorage", "ServerScriptService": "ServerScriptService",
    "StarterGui": "StarterGui", "StarterPlayer": "StarterPlayer", "RunService": "RunService",
    "TweenService": "TweenService", "UserInputService": "UserInputService",
    "HttpService": "HttpService", "Debris": "Debris", "Lighting": "Lighting",
    "SoundService": "SoundService", "CollectionService": "CollectionService",
    "PathfindingService": "PathfindingService", "MarketplaceService": "MarketplaceService",
    "TeleportService": "TeleportService", "DataStoreService": "DataStoreService",
    "MessagingService": "MessagingService", "TextService": "TextService",
    "GuiService": "GuiService", "ContextActionService": "ContextActionService",
    "ProximityPromptService": "ProximityPromptService", "Teams": "Teams",
    "Chat": "Chat", "InsertService": "InsertService", "PhysicsService": "PhysicsService",
}

# Event callback parameter names
EVENT_PARAMS = {
    "Touched": ["hit"], "TouchEnded": ["hit"],
    "PlayerAdded": ["player"], "PlayerRemoving": ["player"],
    "CharacterAdded": ["character"], "CharacterRemoving": ["character"],
    "CharacterAppearanceLoaded": ["character"],
    "ChildAdded": ["child"], "ChildRemoved": ["child"],
    "DescendantAdded": ["descendant"], "DescendantRemoving": ["descendant"],
    "InputBegan": ["input", "gameProcessed"], "InputEnded": ["input", "gameProcessed"],
    "InputChanged": ["input", "gameProcessed"],
    "Heartbeat": ["dt"], "RenderStepped": ["dt"], "Stepped": ["t", "dt"],
    "OnServerEvent": ["player"], "OnServerInvoke": ["player"],
    "HealthChanged": ["health"], "Activated": ["input"], "Triggered": ["player"],
    "MouseClick": ["player"], "Chatted": ["message"], "AncestryChanged": ["child", "parent"],
    "StateChanged": ["oldState", "newState"], "MouseEnter": ["x", "y"], "MouseLeave": ["x", "y"],
}


def looks_generated(name: str) -> bool:
    return any(p.match(name) for p in GENERATED_PATTERNS)


def _next_name(base: str, used: Set[str]) -> str:
    if not base or not base.isidentifier():
        base = "var"
    if base not in used:
        used.add(base)
        return base
    i = 2
    while f"{base}{i}" in used:
        i += 1
    name = f"{base}{i}"
    used.add(name)
    return name


def _camel(s: str) -> str:
    if not s:
        return s
    return s[0].lower() + s[1:] if len(s) > 1 else s.lower()


def offline_clean(source: str) -> Tuple[str, Dict]:
    if not source or not source.strip():
        return source, {"renamed": 0, "comments_added": 0, "rename_map": {}}

    lines = source.splitlines()
    used: Set[str] = set()
    rename_map: Dict[str, str] = {}
    renamed = 0

    def map_var(var: str, candidate: str):
        nonlocal renamed
        if not looks_generated(var) and not (var.startswith("v") or var.startswith("u") or len(var) <= 2):
            return
        if var in rename_map:
            return
        good = _next_name(candidate, used)
        rename_map[var] = good
        renamed += 1

    # 1) GetService
    svc_re = re.compile(
        r"(?:local\s+)?(\w+)\s*=\s*(?:game|Game):GetService\(\s*[\"'](\w+)[\"']\s*\)",
        re.I,
    )
    for line in lines:
        for m in svc_re.finditer(line):
            map_var(m.group(1), SERVICE_MAP.get(m.group(2), m.group(2)))

    # 2) WaitForChild / FindFirstChild*
    child_re = re.compile(
        r"(?:local\s+)?(\w+)\s*=\s*\w+:(?:WaitForChild|FindFirstChild|FindFirstChildOfClass|FindFirstChildWhichIsA)\(\s*[\"'](\w+)[\"']",
        re.I,
    )
    for line in lines:
        for m in child_re.finditer(line):
            map_var(m.group(1), _camel(m.group(2)))

    # 3) LocalPlayer
    lp_re = re.compile(r"(?:local\s+)?(\w+)\s*=\s*\w+\.LocalPlayer\b")
    for line in lines:
        for m in lp_re.finditer(line):
            map_var(m.group(1), "localPlayer")

    # 4) Instance.new
    new_re = re.compile(
        r"(?:local\s+)?(\w+)\s*=\s*Instance\.new\(\s*[\"'](\w+)[\"']",
        re.I,
    )
    for line in lines:
        for m in new_re.finditer(line):
            map_var(m.group(1), _camel(m.group(2)))

    # 5) Require
    req_re = re.compile(
        r"(?:local\s+)?(\w+)\s*=\s*require\s*\(",
        re.I,
    )
    for line in lines:
        for m in req_re.finditer(line):
            map_var(m.group(1), "module")

    # 6) l_Name_0 style → Name
    for line in lines:
        for m in re.finditer(r"\b(l_([A-Za-z_][A-Za-z0-9_]*)_\d+)\b", line):
            full, base = m.group(1), m.group(2)
            map_var(full, base)

    # Apply renames
    cleaned = []
    for line in lines:
        new_line = line
        for old, new in sorted(rename_map.items(), key=lambda x: -len(x[0])):
            new_line = re.sub(rf"\b{re.escape(old)}\b", new, new_line)
        cleaned.append(new_line)

    header = [
        "-- Cleaned by Luau Decompiler Web (offline renamer)",
        f"-- renamed {renamed} identifiers  |  heuristics inspired by BetterDecompiler",
        "",
    ]

    return "\n".join(header + cleaned), {
        "renamed": renamed,
        "comments_added": 2,
        "rename_map": rename_map,
    }
