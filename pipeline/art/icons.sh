#!/bin/bash
# Item art for the shop, the buttons and the Creator Dashboard (Z-Image Turbo, local, mflux).
#   bash tools/art/icons.sh [name...]   # all items, or only the names given
# One look for the whole set: a single object, stylized 3D with hand-painted textures, the game's shrine-horror
# palette, cold moonlight rim from behind and a warm key from the front. Each item is drawn twice (two seeds)
# on a plain backdrop so it cuts out cleanly; tools/art/compose.py cuts out the pick and builds the icons.
M=~/.local/bin/mflux-generate-z-image-turbo
OUT="${ROBLOX_PROJECT_ROOT:-$HOME/Desktop/Projects/Roblox}/assets/generated/art"
STYLE="game item icon, one single object centered with generous empty space around it, stylized 3D render with hand-painted textures, dark Japanese shrine horror fantasy, strong cold blue moonlight rim light from behind, warm soft key light from the front left, crisp readable silhouette, rich detail, high contrast, no text, no letters, no writing, no watermark, no frame, no border"
gen() { # name, subject, backdrop, seed
	"$M" --model mflux-community/z-image-turbo-mflux-q4 --base-model z-image-turbo --steps 9 --width 1024 --height 1024 \
		--seed "$4" --prompt "$2, $STYLE, isolated on a plain flat $3 background" --output "$OUT/$1_$4.png" > "$OUT/$1_$4.log" 2>&1 \
		&& echo "OK $1_$4" || echo "FAIL $1_$4"
}
item() { # name -> SUBJECT, BACK (bash 3.2 on macOS: no associative arrays)
	case $1 in
	crow) SUBJECT="a pair of large black crow wings spread wide open in a V shape, glossy raven-black feathers with a faint violet sheen, long ragged flight feathers, seen from behind, no body, no bird"; BACK="pale grey" ;;
	angel) SUBJECT="a pair of large white angel wings spread wide open in a V shape, soft pure white feathers, long elegant flight feathers, a few tiny glowing pale blue sparkles drifting around them, seen from behind, no body, no person"; BACK="dark charcoal" ;;
	hellfire) SUBJECT="a pair of large phoenix wings spread wide open in a V shape, feathers made of living fire, golden yellow near the base turning orange and deep crimson at the long flaming tips, glowing embers, seen from behind, no body, no bird"; BACK="dark charcoal" ;;
	slap) SUBJECT="a big chunky cartoon glove for slapping, bright red leather with a thick white puffy cuff, open hand with fingers together, palm facing the viewer, tilted as if mid slap"; BACK="dark charcoal" ;;
	ward) SUBJECT="a Japanese paper ofuda talisman charm, a long vertical strip of blank aged cream paper with one bold red mitsudomoe crest painted in its middle, three swirling comma shapes inside a circle, nothing else on the paper, hanging from a short red silk cord, faint pale blue spirit glow around the paper, no writing, no characters, no symbols other than the crest"; BACK="dark charcoal" ;;
	flare) SUBJECT="a handheld red road flare, a red cardboard stick with a black cap at the bottom, burning at the top with a fierce bright red and pink flame, sparks and a little smoke"; BACK="dark charcoal" ;;
	souls) SUBJECT="one glowing soul wisp, a Japanese hitodama, a teardrop-shaped ghostly cyan and white flame with a soft curling tail, bright white hot core"; BACK="dark charcoal" ;;
	souls_small) SUBJECT="a small round glass jar with a cork stopper and a twine knot, holding three glowing cyan soul wisps, ghostly blue-white flames"; BACK="dark charcoal" ;;
	souls_big) SUBJECT="a short old stone Japanese shrine lantern, an ishidoro, overflowing with many glowing cyan soul wisps, ghostly blue-white flames spilling out of its window and swirling up around it"; BACK="dark charcoal" ;;
	double) SUBJECT="two glowing soul wisps spiraling around each other, Japanese hitodama, ghostly cyan and white flames with long curling tails, bright white hot cores"; BACK="dark charcoal" ;;
	revive) SUBJECT="a red Japanese omamori charm pouch embroidered with gold thread and a gold knot cord on top, glowing with warm golden light, a small white feather tucked into its cord"; BACK="dark charcoal" ;;
	*) echo "unknown item $1" >&2; return 1 ;;
	esac
}
names=("$@")
# the wings aren't drawn here: an image model always adds the bird. tools/art/wings_icons.py renders the
# game's own wing models in Blender instead.
[ ${#names[@]} -eq 0 ] && names=(slap ward flare souls souls_small souls_big double revive)
for n in "${names[@]}"; do
	item "$n" || continue
	for seed in 101 202; do gen "$n" "$SUBJECT" "$BACK" $seed; done
done
echo ALL_DONE
