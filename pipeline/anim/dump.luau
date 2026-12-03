-- Dumps a KeyframeSequence verbatim (every Pose's name, CFrame and children, per keyframe) to Studio's log
-- as numbered "ANIMJSON <name> <run> i/n <chunk>" lines, for tools/anim/fetch.py and to_rbxmx.py --raw.
-- No conversion: use it on clips Roblox itself imported (Animation Editor -> Import -> From FBX Animation,
-- which lands in ServerStorage.RBX_ANIMSAVES) to publish them without the editor's publish dialog.
-- Paste into execute_luau (Edit) with SEQ and NAME set.
local SEQ = game.ServerStorage.RBX_ANIMSAVES.Running["mixamo.com"]
local NAME = "scarecrow_run"
local RIG = workspace.ScarecrowRig -- the rig the clip was imported onto

-- Mixamo's pelvis motion (lean, bob, sway) arrives on two root poses, "Armature" and HumanoidRootPart.
-- The Animation Editor plays them; the game doesn't (no bone is called Armature, and HumanoidRootPart is
-- never animated), so in game the body stays stiff and upright. Fold them onto LowerTorso, which carries
-- the whole body. The engine poses a bone as parent * rest * pose, and the Armature pose acts in the
-- mesh's frame (Armature_Composited is identity), so the LowerTorso pose that gives the same pelvis is
-- (H*L)^-1 * Armature * H * HRP * L * LowerTorso, with H and L the HumanoidRootPart and LowerTorso bones'
-- rest CFrames. RIG must be the skinned rig (Bones), not an Auto Setup rig of parts: an earlier version
-- conjugated by a part's world CFrame and swapped the run's hip twist into a sideways rock (measured on
-- the Scarecrow run: published twist -4..2 / tilt -12..8 deg, this fold twist -12..8 / tilt -2..4 deg).
-- Second layout (Mutant Walking/Idle/Swiping): the mesh's name is the root pose holding HumanoidRootPart, and
-- "Armature" is a detached root whose pose is the Armature node's absolute transform (~Armature_Initial,
-- a Z-up frame); LowerTorso's own pose doesn't rotate, so all the hip motion is in Armature. Fold it as
-- Initial^-1 * Armature, turned into Roblox axes by Armature_Composited and pivoted at LowerTorso. Checked by
-- forward kinematics (soles on the ground, a planted foot stays put): Mutant Idle soles -0.06..-0.04 studs,
-- feet slide 0.11; Mutant Swiping soles -0.12..-0.04, pivot foot slides 0.5 while the other steps; it also
-- reproduces the published Mutant Walking to 0.03 deg. Other folds tried floated or slid the feet.
local LOOP = true -- false for one-shot clips (attacks)
local PRIORITY = Enum.AnimationPriority.Movement -- imports come in as Action; Idle for idles, Action for attacks
local H = RIG:FindFirstChild("HumanoidRootPart", true)
local L = RIG:FindFirstChild("LowerTorso", true)
assert(H:IsA("Bone") and L:IsA("Bone"), "RIG must be the skinned rig with Bones")
local AINIT = RIG.InitialPoses.Armature_Initial.Value
local COMP = RIG.InitialPoses.Armature_Composited.Value.Rotation
H, L = H.CFrame, L.CFrame
SEQ = SEQ:Clone()
SEQ.Priority = PRIORITY
SEQ.Loop = LOOP
for _, k in SEQ:GetKeyframes() do
	local arm = k:FindFirstChild("Armature")
	local lt = k:FindFirstChild("LowerTorso", true)
	local hrp = lt and lt.Parent
	if arm and hrp and hrp.Name == "HumanoidRootPart" then
		local move
		if hrp.Parent == arm then -- first layout: Armature > HumanoidRootPart > LowerTorso, poses are deltas
			move = arm.CFrame
			lt.CFrame = (H * L):Inverse() * move * H * hrp.CFrame * L * lt.CFrame
		else -- second layout
			lt.CFrame = L:Inverse() * (COMP * (AINIT:Inverse() * arm.CFrame) * COMP:Inverse()) * L * lt.CFrame
		end
		arm.CFrame, hrp.CFrame = hrp.Parent == arm and CFrame.new() or AINIT, CFrame.new()
	end
end

local function r(x)
	return math.round(x * 100000) / 100000
end
local function pose(p)
	local kids = {}
	for _, c in p:GetChildren() do
		if c:IsA("Pose") then
			table.insert(kids, pose(c))
		end
	end
	local cf = { p.CFrame:GetComponents() } -- x, y, z, R00..R22
	for i, v in cf do
		cf[i] = r(v)
	end
	return { p.Name, cf, kids, p.Weight }
end
local keys = {}
for _, k in SEQ:GetKeyframes() do
	local roots = {}
	for _, c in k:GetChildren() do
		if c:IsA("Pose") then
			table.insert(roots, pose(c))
		end
	end
	table.insert(keys, { r(k.Time), roots })
end
table.sort(keys, function(a, b)
	return a[1] < b[1]
end)
local json = game:GetService("HttpService"):JSONEncode({ name = NAME, raw = true, loop = SEQ.Loop, priority = SEQ.Priority.Value, keys = keys })
local run, CHUNK = tostring(math.floor(os.clock() * 1000)), 700
local n = math.ceil(#json / CHUNK)
for c = 1, n do
	print(string.format("ANIMJSON %s %s %d/%d %s", NAME, run, c, n, json:sub((c - 1) * CHUNK + 1, c * CHUNK)))
end
return string.format("%s: %d keys, %d bytes in %d chunks", NAME, #keys, #json, n)
