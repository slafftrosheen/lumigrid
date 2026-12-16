"""Reopen the delivered Blender file in a clean process and audit the packed images."""
import bpy as b, json
from pathlib import Path
D=Path(__file__).resolve().parents[1]
b.ops.wm.open_mainfile(filepath=str(D/'LumiGrid.blend'))
S=b.context.scene
images=[i for i in b.data.images if i.source=='FILE']
assert all(i.packed_file for i in images) and len(images)>=16
results={'blender':b.app.version_string,'packed':len(images),'objects':len(S.objects),'units':S.unit_settings.scale_length,'frames':{}}
for frame in (1,70):
    S.frame_set(frame)
    results['frames'][frame]=dict(camera=S.camera.name)
    for name in ['RevE-front','R10-front','E-PCB','R-PCB','RevE-rear','R10-rear']:
        obj=S.objects[name]
        results['frames'][frame][name]=[list(obj.dimensions),obj.parent.location.z]
    assert S.objects['RevE-front'].parent.location.z==(0 if frame==1 else 56)
    assert S.objects['R10-front'].parent.location.z==(0 if frame==1 else 76)
print(results)
(D/'review/blender.json').write_text(json.dumps(results,indent=2))
