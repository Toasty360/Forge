-- The two flying loops (client/Controls FLY_ANIM), keyframed by hand. Paste into execute_luau (Edit): builds
-- ServerStorage.FlyHover and ServerStorage.FlyGlide and returns them as raw-dump JSON for to_rbxmx.py.
-- Hover: upright, legs nearly straight and together, toes pointed, arms a little out, drifting slowly.
-- Glide: legs trailing straight back, toes pointed, arms swept back along the sides.
-- (Roblox's Levitation pack, used before, bent both knees ~65 degrees: it looked like kneeling in the air.)
-- Joint frames are the R15 rig attachments (identity rotation): X right, Y up, -Z forward. Hip/shoulder +X
-- swings the limb forward, knee -X bends it back, ankle -X points the toes, right shoulder +Z raises the
-- arm out to the side (left: -Z).
local function A(x, y, z)
	return CFrame.Angles(x or 0, y or 0, z or 0)
end
local CLIPS = {
	FlyHover = { length = 2.4, keys = {
		{ 0, { Waist = A(0.04), Neck = A(-0.04), LeftHip = A(0.07), RightHip = A(0.02), LeftKnee = A(-0.22), RightKnee = A(-0.12),
			LeftAnkle = A(-0.5), RightAnkle = A(-0.45), LeftShoulder = A(-0.05, 0, -0.3), RightShoulder = A(-0.05, 0, 0.34),
			LeftElbow = A(0.25), RightElbow = A(0.2), LeftWrist = A(0.1), RightWrist = A(0.1) } },
		{ 1.2, { Waist = A(0.06), Neck = A(-0.06), LeftHip = A(0.02), RightHip = A(0.08), LeftKnee = A(-0.12), RightKnee = A(-0.24),
			LeftAnkle = A(-0.45), RightAnkle = A(-0.52), LeftShoulder = A(-0.08, 0, -0.38), RightShoulder = A(-0.08, 0, 0.42),
			LeftElbow = A(0.3), RightElbow = A(0.28), LeftWrist = A(0.15), RightWrist = A(0.15) } },
	} },
	FlyGlide = { length = 1.6, keys = {
		{ 0, { Waist = A(-0.08), Neck = A(0.12), LeftHip = A(-0.16), RightHip = A(-0.1), LeftKnee = A(-0.14), RightKnee = A(-0.08),
			LeftAnkle = A(-0.7), RightAnkle = A(-0.65), LeftShoulder = A(-0.4, 0, -0.22), RightShoulder = A(-0.4, 0, 0.22),
			LeftElbow = A(0.12), RightElbow = A(0.12), LeftWrist = A(-0.1), RightWrist = A(-0.1) } },
		{ 0.8, { Waist = A(-0.1), Neck = A(0.14), LeftHip = A(-0.1), RightHip = A(-0.17), LeftKnee = A(-0.08), RightKnee = A(-0.15),
			LeftAnkle = A(-0.65), RightAnkle = A(-0.72), LeftShoulder = A(-0.44, 0, -0.26), RightShoulder = A(-0.44, 0, 0.26),
			LeftElbow = A(0.16), RightElbow = A(0.16), LeftWrist = A(-0.12), RightWrist = A(-0.12) } },
	} },
}
local JOINT = { UpperTorso = "Waist", Head = "Neck", LeftUpperArm = "LeftShoulder", LeftLowerArm = "LeftElbow", LeftHand = "LeftWrist",
	RightUpperArm = "RightShoulder", RightLowerArm = "RightElbow", RightHand = "RightWrist", LeftUpperLeg = "LeftHip",
	LeftLowerLeg = "LeftKnee", LeftFoot = "LeftAnkle", RightUpperLeg = "RightHip", RightLowerLeg = "RightKnee", RightFoot = "RightAnkle" }
local CHILDREN = { LowerTorso = { "UpperTorso", "LeftUpperLeg", "RightUpperLeg" }, UpperTorso = { "Head", "LeftUpperArm", "RightUpperArm" },
	LeftUpperArm = { "LeftLowerArm" }, LeftLowerArm = { "LeftHand" }, RightUpperArm = { "RightLowerArm" }, RightLowerArm = { "RightHand" },
	LeftUpperLeg = { "LeftLowerLeg" }, LeftLowerLeg = { "LeftFoot" }, RightUpperLeg = { "RightLowerLeg" }, RightLowerLeg = { "RightFoot" } }

local function r(x)
	return math.round(x * 100000) / 100000
end
local out = {}
for name, clip in CLIPS do
	local keys = table.clone(clip.keys)
	table.insert(keys, { clip.length, keys[1][2] }) -- the loop closes on its first pose
	local ks = Instance.new("KeyframeSequence")
	ks.Name, ks.Loop, ks.Priority = name, true, Enum.AnimationPriority.Movement
	local dump = {}
	for _, k in keys do
		local kf = Instance.new("Keyframe")
		kf.Time = k[1]
		local function pose(part)
			local p = Instance.new("Pose")
			p.Name = part
			local j = JOINT[part]
			p.CFrame, p.Weight = j and k[2][j] or CFrame.identity, j and 1 or 0
			p.EasingStyle, p.EasingDirection = Enum.PoseEasingStyle.CubicV2, Enum.PoseEasingDirection.InOut
			local kids = {}
			for _, c in CHILDREN[part] or {} do
				local child, row = pose(c)
				child.Parent = p
				table.insert(kids, row)
			end
			local cf = { p.CFrame:GetComponents() }
			for i, v in cf do
				cf[i] = r(v)
			end
			return p, { part, cf, kids, p.Weight, p.EasingStyle.Value, p.EasingDirection.Value }
		end
		local root, row = pose("LowerTorso")
		root.Parent = kf
		kf.Parent = ks
		table.insert(dump, { r(k[1]), { row } })
	end
	local old = game.ServerStorage:FindFirstChild(name)
	if old then
		old:Destroy()
	end
	ks.Parent = game.ServerStorage
	out[name] = { name = name, raw = true, loop = true, priority = Enum.AnimationPriority.Movement.Value, keys = dump }
end
return game:GetService("HttpService"):JSONEncode(out)
