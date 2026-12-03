"""Batch Hunyuan3D 2.1 on a Colab VM. Inputs: /content/in/<name>.png (cut out, transparent background).
Outputs: /content/out/<name>/ (shape.glb full-res, low.obj at --faces, paint.obj + textures).

  python colab_gen.py shape [names...]   # all shapes first: fast, check them before paying for paint
  python colab_gen.py paint [names...]   # then paint only the keepers (default 512 px / 6 views: drafts)

Run from anywhere; loads models once per stage. Measured on an L4: shape ~3 min, 768/9 paint ~10 min.
"""
import os, sys, glob, gc, shutil, types
os.environ.setdefault('PYTORCH_CUDA_ALLOC_CONF', 'expandable_segments:True')
import torch
from PIL import Image

REPO = '/content/Hunyuan3D-2.1'
os.chdir(REPO)
sys.path[:0] = [REPO, './hy3dshape', './hy3dpaint']
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # only its GLB export uses bpy; we keep OBJ
from torchvision_fix import apply_fix
apply_fix()

stage = sys.argv[1]
names = sys.argv[2:] or [os.path.splitext(os.path.basename(p))[0] for p in sorted(glob.glob('/content/in/*.png'))]
FACES = int(os.environ.get('FACES', 19000))
VIEWS, VIEW_RES = int(os.environ.get('VIEWS', 6)), int(os.environ.get('VIEW_RES', 512))

if stage == 'shape':
    from hy3dshape.pipelines import Hunyuan3DDiTFlowMatchingPipeline
    from hy3dshape.postprocessors import FloaterRemover, DegenerateFaceRemover, FaceReducer
    pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained('tencent/Hunyuan3D-2.1')
    for n in names:
        out = f'/content/out/{n}'
        os.makedirs(out, exist_ok=True)
        img = Image.open(f'/content/in/{n}.png').convert('RGBA')
        img.save(f'{out}/cut.png')
        mesh = pipe(image=img, num_inference_steps=50, octree_resolution=512, guidance_scale=5.0,
                    generator=torch.manual_seed(int(os.environ.get('SEED', 1234))))[0]
        mesh = DegenerateFaceRemover()(FloaterRemover()(mesh))
        mesh.export(f'{out}/shape.glb')
        low = FaceReducer()(mesh, max_facenum=FACES)
        low.export(f'{out}/low.obj')
        print(f'SHAPE_OK {n} {len(mesh.faces)} -> {len(low.faces)} faces', flush=True)
elif stage == 'paint':
    from textureGenPipeline import Hunyuan3DPaintPipeline, Hunyuan3DPaintConfig
    conf = Hunyuan3DPaintConfig(VIEWS, VIEW_RES)
    conf.realesrgan_ckpt_path = 'hy3dpaint/ckpt/RealESRGAN_x4plus.pth'
    conf.multiview_cfg_path = 'hy3dpaint/cfgs/hunyuan-paint-pbr.yaml'
    conf.custom_pipeline = 'hy3dpaint/hunyuanpaintpbr'
    paint = Hunyuan3DPaintPipeline(conf)
    paint.models['multiview_model'].pipeline.vae.enable_slicing()  # decoding all views at once OOMs a 24 GB L4
    for n in names:
        out = f'/content/out/{n}'
        paint(mesh_path=f'{out}/low.obj', image_path=f'{out}/cut.png', output_mesh_path=f'{out}/paint.obj',
              use_remesh=False, save_glb=False)
        gc.collect(); torch.cuda.empty_cache()
        print(f'PAINT_OK {n}', flush=True)
for n in names:
    shutil.make_archive(f'/content/{n}_colab', 'zip', f'/content/out/{n}')
print('GEN_DONE', flush=True)
