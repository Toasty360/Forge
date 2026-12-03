#!/bin/bash
# Key art for Tower of Souls (Z-Image Turbo, local, mflux): the experience icon and the thumbnails. Two seeds
# each; tools/art/brand.py puts the logo on the picks. The title is set in type there, never drawn by the model.
#   bash tools/art/keyart.sh [name...]
M=~/.local/bin/mflux-generate-z-image-turbo
OUT="${ROBLOX_PROJECT_ROOT:-$HOME/Desktop/Projects/Roblox}/assets/generated/art"
LOOK="cinematic dark fantasy horror game key art, Japanese shrine at night, painterly 3D render, deep indigo night with cold silver moonlight, vermilion red and glowing cyan accents, strong silhouettes, dramatic rim light, volumetric mist, high contrast, sharp focus, no text, no letters, no logo, no watermark, no border"
gen() { # name, width, height, seed, scene
	"$M" --model mflux-community/z-image-turbo-mflux-q4 --base-model z-image-turbo --steps 9 --width "$2" --height "$3" \
		--seed "$4" --prompt "$5, $LOOK" --output "$OUT/$1_$4.png" > "$OUT/$1_$4.log" 2>&1 && echo "OK $1_$4" || echo "FAIL $1_$4"
}
scene() {
	case $1 in
	icon) SCENE="a huge red Japanese torii gate in the foreground framing a colossal ancient black stone tower that rises into the night sky, a narrow stone walkway spiralling around the outside of the tower, a giant full moon right behind the top of the tower, glowing cyan soul wisps drifting up along the walkway, low swirling mist, centered symmetrical composition, viewed from below" ;;
	chase) SCENE="a small lone adventurer in a hooded cloak running up a narrow stone walkway that spirals around the outside of a colossal ancient stone tower, looking back over the shoulder in fear, behind them on the walkway a very tall thin pale faceless creature with long arms reaching out, a sheer drop to a misty swamp far below, full moon, glowing cyan soul wisps, dynamic low angle" ;;
	flight) SCENE="a lone figure with large glowing white feathered wings flying up beside a colossal ancient stone tower with a stone walkway spiralling around it, storm clouds and a giant full moon above, another figure far below with wings of fire, glowing cyan soul wisps streaming past, sense of great height, dynamic upward perspective" ;;
	shrine) SCENE="a Japanese shrine courtyard on a small island in a dark swamp at night, a giant gnarled dead tree whose branches hang with empty rusted iron cages lit by embers, stone lanterns glowing warm orange along a path to a red torii gate, beyond it a colossal ancient stone tower rising into the clouds under a full moon, the eyes of a crocodile glinting in the black water" ;;
	*) return 1 ;;
	esac
}
names=("$@")
[ ${#names[@]} -eq 0 ] && names=(icon chase flight shrine)
for n in "${names[@]}"; do
	scene "$n" || { echo "unknown $n"; continue; }
	if [ "$n" = icon ]; then w=1024; h=1024; else w=1536; h=864; fi
	for seed in 7 8; do gen "$n" $w $h $seed "$SCENE"; done
done
echo ALL_DONE
