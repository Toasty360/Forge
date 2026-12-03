# UniRig on a Colab VM (python 3.13 system, so its own 3.11 venv). Setup, then rig one mesh:
#   colab upload -s S tools/gen3d/colab_unirig.sh /content/colab_unirig.sh; upload each fitted mesh to /content/ur_in/<name>.glb
#   then on the VM, in the background: nohup bash /content/colab_unirig.sh > /content/unirig.log 2>&1 &
set -x
cd /content
test -d UniRig || git clone -q --depth 1 https://github.com/VAST-AI-Research/UniRig
pip install -q uv
uv python install 3.11
test -x /content/ur311/bin/python || uv venv -p 3.11 /content/ur311
# Colab sets UV_SYSTEM_PYTHON=true, which makes uv ignore the venv and install into the system Python 3.13
export UV_SYSTEM_PYTHON=false UV_PYTHON=/content/ur311/bin/python VIRTUAL_ENV=/content/ur311 PATH=/content/ur311/bin:$PATH
uv pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cu124
cd /content/UniRig
grep -v -E "^(flash_attn|bpy)" requirements.txt > /tmp/ur_req.txt
uv pip install -r /tmp/ur_req.txt bpy==4.2.0 spconv-cu124
uv pip install torch_scatter torch_cluster -f https://data.pyg.org/whl/torch-2.5.1+cu124.html
uv pip install https://github.com/Dao-AILab/flash-attention/releases/download/v2.7.4.post1/flash_attn-2.7.4.post1+cu12torch2.5cxx11abiFALSE-cp311-cp311-linux_x86_64.whl
uv pip install numpy==1.26.4
python -c "import torch, bpy, spconv, torch_scatter, torch_cluster, flash_attn; print('UR_IMPORTS_OK', torch.cuda.is_available())"
cd /content/UniRig && mkdir -p /content/ur_out
# rig every fitted mesh in /content/ur_in/<name>.glb -> /content/ur_out/<name>_rigged.glb
for f in /content/ur_in/*.glb; do
  n=$(basename "$f" .glb)
  bash launch/inference/generate_skeleton.sh --input "$f" --output /content/ur_out/${n}_skeleton.fbx --seed 12
  bash launch/inference/generate_skin.sh --input /content/ur_out/${n}_skeleton.fbx --output /content/ur_out/${n}_skin.fbx
  bash launch/inference/merge.sh --source /content/ur_out/${n}_skin.fbx --target "$f" --output /content/ur_out/${n}_rigged.glb
  echo "UR_OK $n"
done
ls -la /content/ur_out
echo UR_RUN_DONE
