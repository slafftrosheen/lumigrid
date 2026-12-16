"""Make the exploded view usable when scrubbing the packed master. Blender 4.5."""
from pathlib import Path
import bpy as b
D=Path(__file__).resolve().parents[1]
b.ops.wm.open_mainfile(filepath=str(D/'LumiGrid.blend'))
b.context.preferences.filepaths.save_version=0
s=b.context.scene
s.frame_set(1)
def position(name,xyz):
    a=s.objects[name];a.keyframe_insert(data_path='location',frame=1)
    a.location=xyz;a.keyframe_insert(data_path='location',frame=70)
position('Seamless paper',(0,0,-300))
position('RevE | move assembly',(-62,0,18))
position('R10 | move assembly',(46,0,0))
for area in b.context.screen.areas:
    if area.type=='VIEW_3D':
        area.spaces.active.shading.type='MATERIAL'
        area.spaces.active.shading.use_scene_world=True
        area.spaces.active.shading.use_scene_lights=True
s.frame_set(70)
s.camera.data.lens=69
s.frame_set(1)
notes=b.data.texts.new('START HERE')
notes.write('LumiGrid   /   Reclame Fabriek\nFrame 1   •   complete pair\nFrame 70   •   exploded presentation\nF12   •   Cycles render\nCollections separate the two products. Move each with its assembly root.\nUse the STEP files and fit notes for engineering. Purchased items, display imagery and cables are illustrative.\n')
b.ops.wm.save_as_mainfile(filepath=str(D/'LumiGrid.blend'),compress=True)
