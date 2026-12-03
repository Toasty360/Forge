import type { NodeTypes } from '@xyflow/react';
import { ForgeNode } from './ForgeNode';
import { GroupNode } from './GroupNode';
import { NoteNode } from './NoteNode';

export const NODE_TYPES: NodeTypes = {
  text_prompt: ForgeNode,
  image_upload: ForgeNode,
  model_upload: ForgeNode,
  text_to_image: ForgeNode,
  edit_image: ForgeNode,
  multi_view: ForgeNode,
  character_sheet: ForgeNode,
  re_angle: ForgeNode,
  cutout: ForgeNode,
  props_extraction: ForgeNode,
  prop_variations: ForgeNode,
  image_to_3d: ForgeNode,
  texture_paint: ForgeNode,
  retopology: ForgeNode,
  stylize_model: ForgeNode,
  auto_uv_bake: ForgeNode,
  repair: ForgeNode,
  rig: ForgeNode,
  animate: ForgeNode,
  export_model: ForgeNode,
  export_roblox: ForgeNode,
  note: NoteNode,
  group: GroupNode,
};
