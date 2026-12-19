"""FastAPI routers, one module per product section.

Each module exposes a single ``router`` (an ``APIRouter`` with its URL prefix and
tag) that :mod:`aitu_backend.main` includes.

The text-notation MVP (``/scores`` and ``/sequence``) was deleted in implementation 02,
Phase 1 (Q-4), and the old Piano Library router (``/library``: playground, ``.npz``, promotions) in
Phase 3.
``/projects`` is the Personal Vault (Phase 3: duplicate; Phase 5: the rest; Phase 6: save to the
library, edit a version) and ``/library`` the Private Library's songs, artists and versions (Phase
6), ``/passages`` Recording in Sheet (Phase 9), and ``/playlists`` the songs playlists of the
Private Library (Phase 10), ``/public`` the Public Library (Phase 13), ``/requests`` the requests
to it and ``/shares`` and ``/shared`` the shared libraries (Phase 14). ``/folders`` and ``/metadata``
are the folders and the metadata of My projects and My Library (implementation 04-3, Phase 1).
``/auth`` signs in and ``/admin`` is the master user's (Phase 4; the review of requests, Phase 14).

``/sound`` is the piano sound setting of the user and the excerpts of the Settings page (implementation 10, Phase 2).

``/pdf`` makes a piece from the PDF of a printed sheet (implementation 07, Phase 7).

``/classical`` is the classical music section: composer, genre and the works filed from sheet-music PDFs (implementation 09,
Phase 6).

``/video`` brings a Synthesia video in, samples its frames and reads the
falling rectangles off them; ``/frame-examples`` is where a detection rule earns
its place before it is trusted on one.

``/matrix`` runs the model and serves the notes it heard. ``/pieces`` is the flow
page's view of a piece: the state of each step, the notes as columns and their
edits (implementation 08, Phase 5). ``/sheet`` is the piano sheet of a part, its
edits and the AI writing it (implementation 03). The ``/time`` router, which
served the vexflow-v2 sheet (its score, peaks, ladder and readings), was deleted in
implementation 03, Phase 10 with that sheet; the ``/notation`` router, which built
a beats-based score document, was deleted in P4.2 together with the tab that read
it.
"""

from aitu_backend.api.admin import router as admin_router
from aitu_backend.api.audio import router as audio_router
from aitu_backend.api.auth import router as auth_router
from aitu_backend.api.classical import router as classical_router
from aitu_backend.api.folders import router as folders_router
from aitu_backend.api.frame_examples import router as frame_examples_router
from aitu_backend.api.library import router as library_router
from aitu_backend.api.matrix import router as matrix_router
from aitu_backend.api.metadata import router as metadata_router
from aitu_backend.api.passages import router as passages_router
from aitu_backend.api.pdf import router as pdf_router
from aitu_backend.api.pdf_ingest import router as pdf_ingest_router
from aitu_backend.api.pieces import router as pieces_router
from aitu_backend.api.playlists import router as playlists_router
from aitu_backend.api.projects import router as projects_router
from aitu_backend.api.public import router as public_router
from aitu_backend.api.requests import router as requests_router
from aitu_backend.api.shares import router as shares_router
from aitu_backend.api.sheet import router as sheet_router
from aitu_backend.api.sound import router as sound_router
from aitu_backend.api.video import router as video_router
from aitu_backend.api.youtube import router as youtube_router

#: Answer without a session: signing in (implementation 02, plan section 9.2).
OPEN_ROUTERS = [auth_router]
#: A session, then the rights of the project the route names (section 9.3).
USER_ROUTERS = [
    audio_router,
    classical_router,
    folders_router,
    library_router,
    matrix_router,
    metadata_router,
    passages_router,
    pdf_router,
    pieces_router,
    playlists_router,
    projects_router,
    public_router,
    requests_router,
    shares_router,
    sheet_router,
    sound_router,
    youtube_router,
    video_router,
]
#: A session of the master user: Lab's examples and Admin.
MASTER_ROUTERS = [frame_examples_router, admin_router, pdf_ingest_router]

#: Included by the app factory in this order.
ALL_ROUTERS = OPEN_ROUTERS + USER_ROUTERS + MASTER_ROUTERS

__all__ = [
    "ALL_ROUTERS",
    "MASTER_ROUTERS",
    "OPEN_ROUTERS",
    "USER_ROUTERS",
    "admin_router",
    "audio_router",
    "auth_router",
    "classical_router",
    "folders_router",
    "frame_examples_router",
    "library_router",
    "matrix_router",
    "metadata_router",
    "passages_router",
    "pdf_ingest_router",
    "pieces_router",
    "playlists_router",
    "projects_router",
    "public_router",
    "requests_router",
    "shares_router",
    "sheet_router",
    "sound_router",
    "video_router",
    "youtube_router",
]
