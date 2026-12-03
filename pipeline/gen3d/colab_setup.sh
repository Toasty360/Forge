# Hunyuan3D 2.1 on a Colab VM (system Python 3.13), everything that worked on 2026-11-29. Run in the
# background (nohup bash colab_setup.sh > /content/setup.log 2>&1 &): a CLI connection drop kills foreground runs.
# After `colab_cache.sh restore` the repo, weights and builds are already there; this only redoes pip installs.
set -x
cd /content
test -d Hunyuan3D-2.1 || git clone -q --depth 1 https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1
cd /content/Hunyuan3D-2.1
# requirements.txt pins Python-3.10 wheels; install what inference imports
pip install -q transformers==4.46.0 diffusers==0.30.0 huggingface-hub==0.30.2 accelerate einops omegaconf pytorch-lightning==1.9.5 \
  opencv-python-headless scikit-image trimesh pymeshlab pygltflib xatlas timm torchdiffeq peft rembg onnxruntime pybind11 ninja
# basicsr 1.4.2's setup.py breaks on Python 3.13 (exec() no longer fills locals()): build a patched copy,
# or install the wheel colab_cache.sh saved on Drive
W=$(ls /content/drive/MyDrive/towerclimb_colab_cache/wheels/basicsr-*.whl 2>/dev/null | head -1)
if [ -n "$W" ]; then pip install -q --no-deps "$W"; else
python - <<'PY'
import json, tarfile, urllib.request
d = json.load(urllib.request.urlopen('https://pypi.org/pypi/basicsr/1.4.2/json'))
urllib.request.urlretrieve(next(u['url'] for u in d['urls'] if u['packagetype'] == 'sdist'), '/tmp/bsr.tgz')
tarfile.open('/tmp/bsr.tgz').extractall('/tmp')
p = '/tmp/basicsr-1.4.2/setup.py'
s = open(p).read().replace("exec(compile(f.read(), version_file, 'exec'))", "ns = {}; exec(compile(f.read(), version_file, 'exec'), ns)").replace("return locals()['__version__']", "return ns['__version__']")
open(p, 'w').write(s)
PY
pip install -q --no-build-isolation --no-deps /tmp/basicsr-1.4.2
fi
pip install -q --no-deps realesrgan
(cd hy3dpaint/custom_rasterizer && pip install -q --no-build-isolation -e .)
# compile_mesh_painter.sh needs python3-config, which Colab lacks
ls hy3dpaint/DifferentiableRenderer/mesh_inpaint_processor*.so >/dev/null 2>&1 || (cd hy3dpaint/DifferentiableRenderer && c++ -O3 -Wall -shared -std=c++11 -fPIC $(python -m pybind11 --includes) mesh_inpaint_processor.cpp -o mesh_inpaint_processor$(python -c "import sysconfig;print(sysconfig.get_config_var('EXT_SUFFIX'))"))
mkdir -p hy3dpaint/ckpt && (test -f hy3dpaint/ckpt/RealESRGAN_x4plus.pth || wget -q https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth -P hy3dpaint/ckpt)
python -c "import sys; sys.path[:0]=['/content/Hunyuan3D-2.1','hy3dpaint']; from torchvision_fix import apply_fix; apply_fix(); import diffusers, pymeshlab, xatlas, custom_rasterizer; from realesrgan import RealESRGANer; print('SETUP_OK')"
echo SETUP_DONE
