"""Source-editor capture texture preparation; scoped settings, no asset writes."""
import time
import run as live
from static_render_settings import StaticRenderSettings


class CaptureTextureReadiness(StaticRenderSettings):
    def __init__(self,instance,game):
        super().__init__(instance,game,{
            'Editor.AsyncTextureCompilation':0,
            'r.Streaming.FullyLoadUsedTextures':1,
            'r.MaxAnisotropy':16})

    def prepare(self,session,pose,frames=30):
        # FinishAll is registered in UE5.5 TextureCompiler.cpp. Disabling async
        # compilation also prevents newly requested textures using placeholders.
        # RPC timeout and the caller's outer deadline bound this operation.
        start=time.monotonic()
        with self.instance.begin_frame():
            ok=live.try_execute_console_command(game=self.game,player_controller=self.pc,
                command='Editor.AsyncTextureCompilationFinishAll')
            if not ok: raise ValueError('Texture compilation finish command failed')
        with self.instance.end_frame(single_step=True): pass
        session.warmup(pose,frames)
        return dict(settings=self.readbacks,finish_compilation_command_returned=True,
            warmup_frames=frames,elapsed_seconds=time.monotonic()-start,
            scope='Synchronous texture compilation, full used-texture residency requested; not a per-texture mip-count certificate')
