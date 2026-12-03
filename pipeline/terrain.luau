-- Lobby terrain. Run once in Studio Edit mode (Studio MCP execute_luau, Edit); terrain is saved in the place.
-- A square of swamp around the tower: dirt and mud patches on dry land (the tower's square and the
-- lobby island, shaped by Swamp.isLand) and murky water with a mud bed everywhere else.
-- Past the square, server/Lobby.luau lays flat ground parts out into the fog.
local Swamp = require(game.ServerScriptService.Server.Swamp)
local T = workspace.Terrain
T:Clear()

local C, HALF = Swamp.CENTER, Swamp.HALF
local GROUND, BED, WATER = 1, -8, Swamp.SURFACE
local STEP, BOTTOM = 4, -14
-- Columns are centred on voxels (4k + 2) so each fills whole voxel columns. Measured that way, a solid
-- FillBlock's surface shows up 2 studs above its top; water's sits right at its top.
local SOLID_OFFSET = 2
local function voxel(v)
	return math.floor(v / 4) * 4 + 2
end

T:SetMaterialColor(Enum.Material.Ground, Color3.fromRGB(72, 62, 56))
T:SetMaterialColor(Enum.Material.Mud, Color3.fromRGB(46, 40, 32))
T.WaterColor = Color3.fromRGB(26, 32, 18) -- murky green-black
T.WaterTransparency = 0.05
T.WaterReflectance = 0.35
T.WaterWaveSize = 0.04
T.WaterWaveSpeed = 3

local function fill(x, z, top, mat)
	T:FillBlock(CFrame.new(x, (BOTTOM + top) / 2, z), Vector3.new(STEP, top - BOTTOM, STEP), mat)
end

for x = voxel(C.X - HALF), C.X + HALF, STEP do
	for z = voxel(C.Y - HALF), C.Y + HALF, STEP do
		if Swamp.isLand(x, z) then
			fill(x, z, GROUND - SOLID_OFFSET, math.noise(x / 40, z / 40, 1.7) > 0.25 and Enum.Material.Mud or Enum.Material.Ground)
		else
			local bed = BED - SOLID_OFFSET
			fill(x, z, bed, Enum.Material.Mud)
			T:FillBlock(CFrame.new(x, (bed + WATER) / 2, z), Vector3.new(STEP, WATER - bed, STEP), Enum.Material.Water)
		end
	end
	task.wait()
end
return "terrain done"
