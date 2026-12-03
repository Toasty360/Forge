-- The Slap Glove swing (shared/Items Slap.anim), keyframed by hand. Paste into execute_luau (Edit): builds
-- ServerStorage.Slap (KeyframeSequence), then to_rbxmx-style upload via Open Cloud (see assets/mixamo/README).
-- Upper body only (LowerTorso is a weight-0 container), so walking legs keep walking under it.
-- A forehand slap with an open hand: wind up (torso turns away, arm out and cocked back by the head), whip
-- across at shoulder height with the arm nearly straight (contact about 0.2 s in), follow through past the
-- left shoulder, settle and let go.
-- Joint frames are the R15 rig attachments (identity rotation): X right, Y up, -Z forward.
local function S(yaw, raise, twist) -- shoulder: twist about the arm, raise out to the side, then swing round
	return CFrame.Angles(0, yaw, 0) * CFrame.Angles(0, 0, raise) * CFrame.Angles(0, twist, 0)
end
local I = CFrame.identity
local KEYS = { -- time, easing to the next key, joint transforms
	{ 0, "CubicV2", "Out", { Waist = I, RightShoulder = I, RightElbow = I, RightWrist = I, LeftShoulder = I, LeftElbow = I, Neck = I } },
	{ 0.13, "Linear", "In", { Waist = CFrame.Angles(0, -0.45, 0), RightShoulder = S(-0.55, 1.35, -1.3), RightElbow = CFrame.Angles(1.5, 0, 0), RightWrist = CFrame.Angles(-0.4, 0, 0), LeftShoulder = CFrame.Angles(0.45, 0, -0.3), LeftElbow = CFrame.Angles(0.5, 0, 0), Neck = CFrame.Angles(0, 0.25, 0) } },
	{ 0.2, "CubicV2", "Out", { Waist = CFrame.Angles(0, 0.15, 0), RightShoulder = S(0.9, 1.45, -0.6), RightElbow = CFrame.Angles(0.35, 0, 0), RightWrist = CFrame.Angles(0.2, 0, 0), LeftShoulder = CFrame.Angles(0.1, 0, -0.25), LeftElbow = CFrame.Angles(0.4, 0, 0), Neck = CFrame.Angles(0, 0.05, 0) } },
	{ 0.28, "CubicV2", "InOut", { Waist = CFrame.Angles(0, 0.5, 0), RightShoulder = S(1.9, 1.3, -0.2), RightElbow = CFrame.Angles(0.5, 0, 0), RightWrist = CFrame.Angles(0.3, 0, 0), LeftShoulder = CFrame.Angles(-0.35, 0, -0.2), LeftElbow = CFrame.Angles(0.3, 0, 0), Neck = CFrame.Angles(0, -0.15, 0) } },
	{ 0.45, "CubicV2", "InOut", { Waist = CFrame.Angles(0, 0.3, 0), RightShoulder = S(1.6, 0.75, 0), RightElbow = CFrame.Angles(0.6, 0, 0), RightWrist = I, LeftShoulder = CFrame.Angles(-0.15, 0, -0.1), LeftElbow = CFrame.Angles(0.2, 0, 0), Neck = CFrame.Angles(0, -0.1, 0) } },
	{ 0.72, "Linear", "In", { Waist = I, RightShoulder = I, RightElbow = I, RightWrist = I, LeftShoulder = I, LeftElbow = I, Neck = I } },
}
local JOINT = { UpperTorso = "Waist", Head = "Neck", RightUpperArm = "RightShoulder", RightLowerArm = "RightElbow", RightHand = "RightWrist", LeftUpperArm = "LeftShoulder", LeftLowerArm = "LeftElbow" }
local CHILDREN = { LowerTorso = { "UpperTorso" }, UpperTorso = { "Head", "RightUpperArm", "LeftUpperArm" }, RightUpperArm = { "RightLowerArm" }, RightLowerArm = { "RightHand" }, LeftUpperArm = { "LeftLowerArm" } }

local ks = Instance.new("KeyframeSequence")
ks.Name, ks.Loop, ks.Priority = "Slap", false, Enum.AnimationPriority.Action
for _, k in KEYS do
	local kf = Instance.new("Keyframe")
	kf.Time = k[1]
	local function pose(part)
		local p = Instance.new("Pose")
		p.Name = part
		local j = JOINT[part]
		if j then
			p.CFrame, p.Weight = k[4][j], 1
			p.EasingStyle, p.EasingDirection = Enum.PoseEasingStyle[k[2]], Enum.PoseEasingDirection[k[3]]
		else
			p.Weight = 0
		end
		for _, c in CHILDREN[part] or {} do
			pose(c).Parent = p
		end
		return p
	end
	pose("LowerTorso").Parent = kf
	kf.Parent = ks
end
local old = game.ServerStorage:FindFirstChild("Slap")
if old then
	old:Destroy()
end
ks.Parent = game.ServerStorage
return ks
