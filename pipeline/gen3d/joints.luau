-- Print joints.json for rig.py from an Auto Setup rig. Paste into execute_luau (Edit) or the Studio
-- command bar after running Avatar Auto Setup on an imported gen3d mesh; set NAME to its model in Workspace.
-- Copy the printed JSON to assets/generated/<name>/joints.json. Positions are relative to the model's
-- bottom centre, the same origin as the fitted .glb.
local NAME = "magma_autosetup"

local function r(v)
	return { math.round(v.X * 1000) / 1000, math.round(v.Y * 1000) / 1000, math.round(v.Z * 1000) / 1000 }
end
local m = workspace[NAME]
local lo, hi = Vector3.new(math.huge, math.huge, math.huge), -Vector3.new(math.huge, math.huge, math.huge)
for _, p in m:GetChildren() do
	if p:IsA("MeshPart") then
		local c, s = p.CFrame, p.Size / 2
		for _, sx in { -1, 1 } do
			for _, sy in { -1, 1 } do
				for _, sz in { -1, 1 } do
					local w = c:PointToWorldSpace(Vector3.new(sx * s.X, sy * s.Y, sz * s.Z))
					lo, hi = lo:Min(w), hi:Max(w)
				end
			end
		end
	end
end
local base = Vector3.new((lo.X + hi.X) / 2, lo.Y, (lo.Z + hi.Z) / 2)
local out = { parts = {}, joints = {} }
for _, p in m:GetChildren() do
	if p:IsA("MeshPart") then
		out.parts[p.Name] = { center = r(p.Position - base) }
	end
end
for _, j in m:GetDescendants() do
	if j:IsA("AnimationConstraint") and j.Attachment0 and j.Attachment1 then
		out.joints[j.Attachment1.Parent.Name] = { parent = j.Attachment0.Parent.Name, pivot = r(j.Attachment0.WorldPosition - base) }
	end
end
local json = game:GetService("HttpService"):JSONEncode(out)
print(json)
return json
