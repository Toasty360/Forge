# Keep Colab setup on Google Drive so later sessions skip downloads and compiles.
# Needs Drive mounted at /content/drive first: the user runs `colab drivemount -s <session>` (Google prompt).
#   bash colab_cache.sh save      # end of a session, after colab_setup.sh (and colab_unirig.sh) have run
#   bash colab_cache.sh restore   # start of a session, then run colab_setup.sh / colab_unirig.sh as usual:
#                                 # they find everything in place and only redo the quick pip installs
# Big trees go in as one tar each: Drive is slow with many small files.
set -e
C=/content/drive/MyDrive/towerclimb_colab_cache
mode=$1
case $mode in
save)
	mkdir -p $C
	# model weights: Hunyuan3D (shape + paint), Hugging Face (UniRig, DINOv2)
	tar -C /root/.cache -cf $C/weights.tar hy3dgen huggingface
	# Hunyuan repo with the built rasterizer, mesh painter .so and RealESRGAN checkpoint
	tar -C /content -cf $C/hunyuan_repo.tar Hunyuan3D-2.1
	# patched basicsr as a wheel (its setup.py is broken on Python 3.13; see colab_setup.sh)
	pip wheel -q --no-build-isolation --no-deps -w $C/wheels /tmp/basicsr-1.4.2 || true
	# UniRig: repo and its Python 3.11 venv (and uv's managed Python the venv points at), if this session
	# installed it (a wings-only session doesn't): an earlier save's copy is kept otherwise
	if [ -d /content/UniRig ]; then
		tar -C /content -cf $C/unirig.tar UniRig ur311
		tar -C /root/.local/share -cf $C/uv_python.tar uv/python 2>/dev/null || true
	fi
	du -sh $C/*
	echo CACHE_SAVED
	;;
restore)
	test -d $C || { echo "no cache at $C"; exit 1; }
	tar -C /root/.cache -xf $C/weights.tar
	tar -C /content -xf $C/hunyuan_repo.tar
	[ -f $C/unirig.tar ] && tar -C /content -xf $C/unirig.tar
	mkdir -p /root/.local/share && tar -C /root/.local/share -xf $C/uv_python.tar 2>/dev/null || true
	echo CACHE_RESTORED
	;;
*)
	echo "usage: colab_cache.sh save|restore"; exit 2
	;;
esac
