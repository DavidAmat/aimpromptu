# Copied from aitu-backend/ocr/lab/granular/scene/__init__.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""One pass of all the detectors of ``lab/granular/det/`` over a whole línea, put together in one JSON (the scene). The contract is ``README.md``.

    from aitu_backend.ocr.granular.scene import Scene, load_scene, crop_scene

``Scene`` needs torch and the detectors: it is imported on first use, so the other names (and the tests of the format) load without the GPU stack.
"""

from .assemble import VERSION, build_scene, check_scene
from .crop import align_crop, crop_scene, cut_scene, load_scene, write_scene

__all__ = ["Scene", "load_scene", "crop_scene", "cut_scene", "align_crop", "write_scene", "build_scene", "check_scene", "VERSION"]


def __getattr__(name):
    if name == "Scene":
        from .scene import Scene

        return Scene
    raise AttributeError(name)
