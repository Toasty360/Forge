-- Converts an R15+ KeyframeSequence (e.g. from Studio's AI animation generator, which leaves its clips in
-- ServerStorage.RBX_ASSISTANT_ANIMGEN) to the plain R15 skeleton our monster rigs use (tools/gen3d/rig.py:
-- bones named like the R15 parts, arms and head straight under UpperTorso). Paste into execute_luau (Edit)
-- with CLIP / MIN_LOOP / MAX_LOOP set; it prints compact JSON that tools/anim/fetch.py saves for to_rbxmx.py.
--   * Spine and Chest are folded into UpperTorso, each Clavicle into its UpperArm, toes dropped.
--   * The clip is cut to its most seamless loop between MIN_LOOP and MAX_LOOP seconds.
--   * The hips' drift over that loop is removed, so walks and runs play in place (the game moves the monster).
local CLIP = "slowLimpingZombieWal"
local MIN_LOOP, MAX_LOOP = 0.8, 2.6 -- seconds; idles want longer (2 to 5)
local SKIP = 0.4 -- seconds ignored at the start (generated clips often settle in)
local STEP = 2 -- keep every STEP-th frame (30 fps source -> 15 keys/s; Roblox blends between keys)

local seq = game.ServerStorage.RBX_ASSISTANT_ANIMGEN[CLIP]
local BONES = { "LowerTorso", "UpperTorso", "Head", "LeftUpperArm", "LeftLowerArm", "LeftHand", "RightUpperArm",
	"RightLowerArm", "RightHand", "LeftUpperLeg", "LeftLowerLeg", "LeftFoot", "RightUpperLeg", "RightLowerLeg", "RightFoot" }

-- per keyframe: name -> pose CFrame, converted to our hierarchy
local frames = {}
local kfs = seq:GetKeyframes()
table.sort(kfs, function(a, b)
	return a.Time < b.Time
end)
for _, k in kfs do
	local raw = {}
	for _, p in k:GetDescendants() do
		if p:IsA("Pose") then
			raw[p.Name] = p.CFrame
		end
	end
	local id = CFrame.new()
	local f = { time = k.Time }
	for _, n in BONES do
		f[n] = raw[n] or id
	end
	f.UpperTorso = f.UpperTorso * (raw.Spine or id) * (raw.Chest or id)
	f.LeftUpperArm = (raw.LeftClavicle or id) * f.LeftUpperArm
	f.RightUpperArm = (raw.RightClavicle or id) * f.RightUpperArm
	table.insert(frames, f)
end

-- most seamless loop: pose difference between start and end frames (and between their neighbours, so the
-- motion's direction matches too)
local function angle(a, b)
	local _, ang = (a:Inverse() * b):ToAxisAngle()
	return ang
end
local function diff(i, j)
	local d = 0
	for _, n in BONES do
		if n ~= "LowerTorso" then
			d += angle(frames[i][n], frames[j][n])
		end
	end
	local lt = frames[i].LowerTorso.Position - frames[j].LowerTorso.Position
	return d + math.abs(lt.Y) * 2 -- hips height must match; horizontal drift is removed below
end
local fps = (#frames - 1) / frames[#frames].time
-- The seam is judged against how much the clip moves: a stretch where the body stands still has a perfect
-- seam but is useless (generated runs often stand for a second or two first). Score = seam / average
-- per-frame motion inside the loop, i.e. the seam measured in "frames of motion"; under ~1 it can't be seen.
local moved = { 0 } -- moved[k] = summed pose change from frame 1 to frame k
for k = 2, #frames do
	moved[k] = moved[k - 1] + diff(k - 1, k)
end
local best, bi, bj, seam = math.huge, 1, #frames, 0
for i = math.max(2, math.floor(SKIP * fps) + 1), #frames - 1 do
	-- loop length a multiple of STEP, so the kept keys land evenly up to the seam
	for j = i + STEP * math.ceil(MIN_LOOP * fps / STEP), math.min(#frames - 1, i + math.floor(MAX_LOOP * fps)), STEP do
		local d = diff(i, j) + 0.5 * diff(i - 1, j - 1) + 0.5 * diff(i + 1, j + 1)
		local score = d / math.max((moved[j] - moved[i]) / (j - i), 1e-3)
		if score < best then
			best, bi, bj, seam = score, i, j, d
		end
	end
end

-- cut [bi, bj) (bj is the loop's seam, the writer closes it with a copy of the first key), remove the hips' straight-line drift across it, write compact numbers
local p0, p1 = frames[bi].LowerTorso.Position, frames[bj].LowerTorso.Position
local out = {}
local function r(x)
	return math.round(x * 1000) / 1000
end
for i = bi, bj - 1, STEP do
	local f = frames[i]
	local t = (i - bi) / (bj - bi)
	local drift = p0:Lerp(p1, t)
	local row = {}
	for _, n in BONES do
		local cf = f[n]
		if n == "LowerTorso" then
			-- sideways/forward: only the sway around the drift line is kept, centred on the rest spot;
			-- height: the bob is kept, any slow rise or sink across the loop removed
			local pos = cf.Position - Vector3.new(drift.X, drift.Y - p0.Y, drift.Z)
			cf = CFrame.new(pos) * cf.Rotation
		end
		local qx, qy, qz, qw
		do
			local ax, ang = cf.Rotation:ToAxisAngle()
			local s = math.sin(ang / 2)
			qx, qy, qz, qw = ax.X * s, ax.Y * s, ax.Z * s, math.cos(ang / 2)
		end
		-- only the hips carry a position; the rest are rotations
		table.insert(row, n == "LowerTorso" and { r(cf.X), r(cf.Y), r(cf.Z), r(qx), r(qy), r(qz), r(qw) } or { r(qx), r(qy), r(qz), r(qw) })
	end
	table.insert(out, row)
end
-- printed with a marker so tools/anim/fetch.py can lift it from Studio's log file (~/Library/Logs/Roblox)
local json = game:GetService("HttpService"):JSONEncode({
	name = CLIP,
	fps = math.round(fps) / STEP,
	seam = math.round(math.deg(seam)),
	score = math.round(best * 10) / 10, -- seam in frames of motion
	from = frames[bi].time,
	bones = BONES,
	frames = out,
})
-- the log cuts lines at ~1000 characters, so it goes out in numbered chunks tagged with this run's id
local run, CHUNK = tostring(math.floor(os.clock() * 1000)), 700
local n = math.ceil(#json / CHUNK)
for c = 1, n do
	print(string.format("ANIMJSON %s %s %d/%d %s", CLIP, run, c, n, json:sub((c - 1) * CHUNK + 1, c * CHUNK)))
end
return string.format("%s: %d keys, loop %.2f s from %.2f s, seam %.1f frames of motion", CLIP, #out, (bj - bi) / fps, frames[bi].time, best)
