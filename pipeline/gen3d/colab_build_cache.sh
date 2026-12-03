#!/bin/bash
# One-shot: fill (or refresh) the Colab cache on Google Drive, so later Colab sessions skip ~20 min of setup.
# Run from the project folder on the Mac:   bash tools/gen3d/colab_build_cache.sh
# The only manual step: approve the Google prompt when Drive is mounted. Takes ~30 min on an L4
# (~1.2 compute units), then stops the session itself, also if anything fails.
# It installs everything (colab_setup.sh, colab_unirig.sh), runs Hunyuan shape + paint and UniRig once on
# Hunyuan's demo image so every model downloads, and saves it all (colab_cache.sh save).
set -u
S=cachebuild
HERE="$(cd "$(dirname "$0")" && pwd)"
trap 'echo "stopping the Colab session"; colab stop -s $S </dev/null >/dev/null 2>&1' EXIT

vm() { # run a shell command on the VM, print its output
	printf 'import subprocess\nr = subprocess.run(%s, shell=True, capture_output=True, text=True)\nprint(r.stdout + r.stderr)\n' "$(python3 -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$1")" | timeout 120 colab exec -s $S </dev/null 2>/dev/null
}

echo "== creating an L4 session"
colab new -s $S --gpu L4 </dev/null || { echo "no L4 available right now, try again later"; exit 1; }

echo "== mounting Google Drive: approve the Google prompt"
colab drivemount -s $S || { echo "Drive mount failed"; exit 1; }

echo "== uploading scripts"
for f in colab_setup.sh colab_unirig.sh colab_gen.py colab_cache.sh; do
	colab upload -s $S "$HERE/$f" /content/$f </dev/null >/dev/null || { echo "upload of $f failed"; exit 1; }
done

echo "== installing and running everything once on the VM (in the background; survives connection drops)"
vm 'cd /content && nohup bash -c "
	(bash colab_cache.sh restore || true)
	bash colab_setup.sh > setup.log 2>&1
	mkdir -p in ur_in && cp Hunyuan3D-2.1/assets/demo.png in/demo.png
	python -u colab_gen.py shape demo > gen.log 2>&1
	python -u colab_gen.py paint demo >> gen.log 2>&1
	cp out/demo/shape.glb ur_in/demo.glb
	bash colab_unirig.sh > unirig.log 2>&1
	bash colab_cache.sh save > cache.log 2>&1
" > /content/build.log 2>&1 &' >/dev/null

echo "== waiting (checks every minute; ~30 min)"
start=$(date +%s)
while true; do
	sleep 60
	out=$(vm 'grep -ahE "SETUP_OK|SHAPE_OK|PAINT_OK|UR_IMPORTS_OK|UR_OK|CACHE_SAVED|Traceback|No space" /content/*.log 2>/dev/null | sort -u | tr "\n" " "')
	echo "  $(( ($(date +%s) - start) / 60 )) min: ${out:-starting...}"
	case "$out" in
		*CACHE_SAVED*) echo "== done: cache saved to Drive (MyDrive/towerclimb_colab_cache)"; vm 'cat /content/cache.log'; exit 0 ;;
		*Traceback*|*"No space"*) echo "== something failed; last log lines:"; vm 'tail -20 /content/build.log /content/*.log'; exit 1 ;;
	esac
	if [ $(( $(date +%s) - start )) -gt 3600 ]; then echo "== over an hour, giving up"; vm 'tail -20 /content/*.log'; exit 1; fi
done
